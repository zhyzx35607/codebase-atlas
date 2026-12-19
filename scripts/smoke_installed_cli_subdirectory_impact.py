"""Verify installed symbol-impact queries from a Git root and nested directory."""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _run(
    command: list[str], *, cwd: Path, environment: dict[str, str], timeout: int = 180
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=cwd,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
    )
    print(f"命令：{shlex.join(command)}")
    print(f"工作目录：{cwd}")
    print(f"退出码：{result.returncode}")
    print("标准输出：")
    print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    if not result.stdout:
        print("（无输出）")
    print("标准错误：")
    print(result.stderr, end="" if result.stderr.endswith("\n") else "\n")
    if not result.stderr:
        print("（无输出）")
    if result.returncode:
        raise RuntimeError(
            f"命令失败：{shlex.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _write(project: Path, relative_path: str, contents: str) -> None:
    target = project / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(contents, encoding="utf-8")


def _tree_snapshot(project: Path) -> tuple[tuple[str, str], ...]:
    files = sorted(
        path
        for path in project.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(project).parts
    )
    return tuple(
        (
            path.relative_to(project).as_posix(),
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        for path in files
    )


def _snapshot_digest(snapshot: tuple[tuple[str, str], ...]) -> str:
    digest = hashlib.sha256()
    for path, contents_digest in snapshot:
        digest.update(path.encode("utf-8") + b"\0")
        digest.update(contents_digest.encode("ascii") + b"\0")
    return digest.hexdigest()


def _git_output(git: list[str], *, project: Path, environment: dict[str, str]) -> str:
    return _run(
        ["git", "-C", str(project), *git],
        cwd=project,
        environment=environment,
    ).stdout.strip()


def _assert_report(output: str, project: Path) -> dict[str, object]:
    report = json.loads(output)
    if report["root_path"] != str(project.resolve()):
        raise AssertionError(
            f"Git 根目录推断错误：{report['root_path']!r}，预期 {str(project)!r}"
        )
    symbol = report["symbol"]
    if (symbol["path"], symbol["line"], symbol["name"]) != (
        "app/core.py",
        1,
        "selected",
    ):
        raise AssertionError(f"目标符号位置不正确：{symbol!r}")
    callers = [
        item
        for item in report["callers"]
        if item["qualname"] == "caller"
        and item["path"] == "app/api.py"
        and item["line"] == 3
        and item["depth"] == 1
    ]
    if len(callers) != 1:
        raise AssertionError(f"未准确定位直接调用方：{report['callers']!r}")
    affected_paths = {item["path"] for item in report["affected_files"]}
    expected_paths = {"app/core.py", "app/api.py"}
    if not expected_paths.issubset(affected_paths):
        raise AssertionError(
            f"受影响文件定位不完整：{affected_paths!r}；预期包含 {expected_paths!r}"
        )
    print(
        "报告核对通过：仓库根目录、selected（app/core.py:1）、"
        "直接调用方 caller（app/api.py:3）、受影响文件位置"
    )
    return report


def _assert_read_only(
    project: Path,
    *,
    expected_tree: tuple[tuple[str, str], ...],
    expected_index: str,
    expected_head: str,
    environment: dict[str, str],
) -> None:
    current_tree = _tree_snapshot(project)
    if current_tree != expected_tree:
        raise AssertionError("查询修改了项目源码或在项目内写入了索引/其他文件")
    current_index = hashlib.sha256(
        (project / ".git" / "index").read_bytes()
    ).hexdigest()
    if current_index != expected_index:
        raise AssertionError("查询修改了 Git 暂存区 index")
    head = _git_output(["rev-parse", "HEAD"], project=project, environment=environment)
    if head != expected_head:
        raise AssertionError(f"查询修改了 HEAD：{expected_head} -> {head}")
    status = _git_output(
        ["status", "--porcelain", "--untracked-files=all"],
        project=project,
        environment=environment,
    )
    if status:
        raise AssertionError(f"查询改变了工作区/暂存区状态：\n{status}")
    _run(
        ["git", "-C", str(project), "diff", "--cached", "--exit-code"],
        cwd=project,
        environment=environment,
    )
    _run(
        ["git", "-C", str(project), "diff", "--exit-code"],
        cwd=project,
        environment=environment,
    )
    print(
        f"源码内容快照 SHA-256（前/后）：{_snapshot_digest(expected_tree)} / {_snapshot_digest(current_tree)}"
    )
    print(f"暂存区 index SHA-256（前/后）：{expected_index} / {current_index}")
    print(f"HEAD（前/后）：{expected_head} / {head}")
    print("只读核对通过：源码内容、暂存区 index 和 HEAD 均未变化")


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-已安装子目录影响-", dir=temporary_root
    ) as temporary:
        root = Path(temporary)
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        environment.pop("PYTHONHOME", None)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["PYTHONNOUSERSITE"] = "1"
        environment["UV_CACHE_DIR"] = str(root / "uv-cache")
        for variable in ("TMPDIR", "TEMP", "TMP"):
            environment[variable] = str(root)

        distribution = root / "分发包"
        _run(
            ["uv", "build", "--out-dir", str(distribution)],
            cwd=REPOSITORY,
            environment=environment,
        )
        wheels = sorted(distribution.glob("codebase_atlas-*.whl"))
        if len(wheels) != 1:
            raise AssertionError(f"预期构建一个 wheel，实际找到：{wheels!r}")

        virtual_environment = root / "隔离环境"
        _run(
            [sys.executable, "-m", "venv", str(virtual_environment)],
            cwd=root,
            environment=environment,
        )
        scripts = virtual_environment / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        atlas = scripts / ("atlas.exe" if os.name == "nt" else "atlas")
        _run(
            [
                str(python),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-input",
                "--no-cache-dir",
                str(wheels[0]),
            ],
            cwd=root,
            environment=environment,
        )
        if not atlas.is_file():
            raise AssertionError(f"安装后没有生成正式 CLI 入口：{atlas}")
        print(f"已安装 CLI：{atlas}")
        print("验收进程 PYTHONPATH：未设置")

        project = root / "中文 示例 项目"
        _write(project, "app/__init__.py", "")
        _write(
            project,
            "app/core.py",
            "def selected(value):\n    return value + 1\n",
        )
        _write(
            project,
            "app/api.py",
            "from app.core import selected\n\n"
            "def caller(value):\n"
            "    return selected(value)\n",
        )
        _write(project, "app/深层/__init__.py", "")
        _write(
            project,
            "app/深层/unrelated.py",
            "def unrelated():\n    return None\n",
        )
        print(f"临时 Git 项目（路径含中文及空格）：{project}")
        _run(
            ["git", "-C", str(project), "init", "--quiet"],
            cwd=root,
            environment=environment,
        )
        for key, value in (
            ("user.name", "Atlas Smoke Test"),
            ("user.email", "atlas-smoke@example.invalid"),
        ):
            _run(
                ["git", "-C", str(project), "config", key, value],
                cwd=root,
                environment=environment,
            )
        _run(
            ["git", "-C", str(project), "add", "--all"],
            cwd=root,
            environment=environment,
        )
        _run(
            [
                "git",
                "-C",
                str(project),
                "-c",
                "commit.gpgsign=false",
                "commit",
                "--quiet",
                "-m",
                "建立只读影响查询验收项目",
            ],
            cwd=root,
            environment=environment,
        )

        expected_tree = _tree_snapshot(project)
        expected_index = hashlib.sha256(
            (project / ".git" / "index").read_bytes()
        ).hexdigest()
        expected_head = _git_output(
            ["rev-parse", "HEAD"], project=project, environment=environment
        )
        print(f"验收项目 HEAD：{expected_head}")

        nested_directory = project / "app" / "深层"
        root_report: dict[str, object] | None = None
        for label, working_directory in (
            ("仓库根目录", project),
            ("两级子目录", nested_directory),
        ):
            print(f"\n--- 从{label}查询 ---")
            output = _run(
                [str(atlas), "impact", "selected", "--format", "json"],
                cwd=working_directory,
                environment=environment,
            ).stdout
            report = _assert_report(output, project)
            if root_report is not None and report != root_report:
                raise AssertionError("根目录与子目录查询结果不一致")
            root_report = report
            _assert_read_only(
                project,
                expected_tree=expected_tree,
                expected_index=expected_index,
                expected_head=expected_head,
                environment=environment,
            )
        print("结果一致性核对通过：根目录与含中文、空格路径的子目录 JSON 完全一致")

    print("安装版 CLI 子目录影响查询验收通过；所有查询退出码均为 0。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
