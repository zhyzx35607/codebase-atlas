"""Verify the installed CLI against a two-commit Git project."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _run(
    command: list[str],
    *,
    cwd: Path,
    environment: dict[str, str],
    timeout: int = 180,
    show_all_output: bool = False,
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
    rendered = shlex.join(command)
    print(f"命令：{rendered}")
    print(f"工作目录：{cwd}")
    print(f"退出码：{result.returncode}")
    output = result.stdout.strip() or result.stderr.strip() or "（无输出）"
    output_lines = output.splitlines()
    for line in output_lines if show_all_output else output_lines[:8]:
        print(f"输出：{line}")
    if result.returncode:
        raise RuntimeError(
            f"命令失败：{rendered}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _write(project: Path, relative_path: str, contents: str) -> None:
    target = project / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(contents, encoding="utf-8")


def _assert_contains(contents: str, *expected: str) -> None:
    missing = [item for item in expected if item not in contents]
    if missing:
        raise AssertionError(f"报告缺少 {missing!r}：\n{contents}")


def _git(project: Path, environment: dict[str, str], *arguments: str) -> str:
    return _run(
        ["git", "-C", str(project), *arguments],
        cwd=project.parent,
        environment=environment,
    ).stdout.strip()


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    with tempfile.TemporaryDirectory(
        prefix="atlas-clean-install-impact-", dir=temporary_root
    ) as temporary:
        root = Path(temporary)
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        environment.pop("PYTHONHOME", None)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["PYTHONNOUSERSITE"] = "1"
        environment["PIP_CACHE_DIR"] = str(root / "pip-cache")
        for variable in ("TMPDIR", "TEMP", "TMP"):
            environment[variable] = str(root)

        distribution = root / "分发包"
        _run(
            ["uv", "build", "--out-dir", str(distribution)],
            cwd=REPOSITORY,
            environment=environment,
            show_all_output=True,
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
            show_all_output=True,
        )
        if not atlas.is_file():
            raise AssertionError(f"安装后没有生成正式 CLI 入口：{atlas}")
        print(f"正式命令路径：{atlas}")

        help_output = _run(
            [str(atlas), "--help"],
            cwd=root,
            environment=environment,
            show_all_output=True,
        )
        _assert_contains(
            help_output.stdout,
            "根据变更文件分析受影响模块",
            "按文件、符号或工作区改动查询直接调用方和受影响模块",
        )
        impact_help = _run(
            [str(atlas), "change-module-impact", "--help"],
            cwd=root,
            environment=environment,
            show_all_output=True,
        )
        _assert_contains(
            impact_help.stdout,
            "本地仓库目录",
            "基准版本",
            "目标版本",
        )

        project = root / "示例 项目"
        project.mkdir()
        _write(project, "app/__init__.py", "")
        _write(
            project,
            "app/core.py",
            "def selected(value):\n    return value.strip().lower()\n",
        )
        _write(
            project,
            "app/service.py",
            "from app.core import selected\n\n"
            "def prepare(value):\n"
            "    return selected(value)\n",
        )
        _write(
            project,
            "app/unrelated.py",
            "def standalone(value):\n    return value\n",
        )
        _git(project, environment, "init", "--quiet", "--template=")
        for key, value in (
            ("user.name", "Atlas Smoke Test"),
            ("user.email", "atlas-smoke@example.invalid"),
        ):
            _git(project, environment, "config", key, value)
        _git(project, environment, "add", "--all")
        _git(project, environment, "commit", "--quiet", "-m", "建立模块调用关系")
        _git(project, environment, "branch", "-M", "main")
        base = _git(project, environment, "rev-parse", "HEAD")

        _git(project, environment, "checkout", "--quiet", "-b", "feature")
        _write(
            project,
            "app/core.py",
            "def selected(value):\n    return value.strip().casefold()\n",
        )
        _git(project, environment, "add", "app/core.py")
        _git(project, environment, "commit", "--quiet", "-m", "调整核心模块行为")
        head = _git(project, environment, "rev-parse", "HEAD")
        if (
            head == base
            or _git(project, environment, "rev-list", "--count", "feature") != "2"
        ):
            raise AssertionError("临时项目必须包含两个不同的真实 Git 提交")

        index_path = root / "外置索引"
        _run(
            [str(atlas), "scan", str(project), "--out", str(index_path)],
            cwd=root,
            environment=environment,
            show_all_output=True,
        )
        if not (index_path / "index.json").is_file():
            raise AssertionError(f"scan 没有生成索引：{index_path / 'index.json'}")

        query = _run(
            [
                str(atlas),
                "change-module-impact",
                "--repo",
                str(project),
                "--atlas",
                str(index_path),
                "--base",
                "main",
                "--head",
                "feature",
                "--format",
                "text",
            ],
            cwd=root,
            environment=environment,
            show_all_output=True,
        )
        _assert_contains(
            query.stdout,
            "变更文件（1）",
            "app/core.py",
            "app.core",
            "受影响下游模块（1）",
            "app.service",
            "依赖路径：app.service → app.core",
        )
        if "app.unrelated" in query.stdout:
            raise AssertionError(f"影响查询误报无关模块：\n{query.stdout}")
        print(
            "干净安装验收通过：两提交差异定位 app.core → app.service，"
            "未误报 app.unrelated。"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
