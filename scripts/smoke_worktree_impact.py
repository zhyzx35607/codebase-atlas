"""在临时 Git 仓库中验证已安装 CLI 的工作区影响查询。"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _invoke(
    command: list[str],
    *,
    cwd: Path,
    environment: dict[str, str],
    timeout: int = 180,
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
    print(f"退出码：{result.returncode}")
    if result.returncode:
        raise RuntimeError(
            f"命令失败：{rendered}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _git(project: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(project), *arguments],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout.strip()


def _git_bytes(project: Path, *arguments: str) -> bytes:
    result = subprocess.run(
        ["git", "-C", str(project), *arguments],
        check=True,
        capture_output=True,
    )
    return result.stdout


def _repository_state(project: Path) -> tuple[str, bytes, bytes]:
    return (
        _git(project, "status", "--porcelain=v1", "--untracked-files=all"),
        _git_bytes(project, "diff", "--cached", "--binary", "HEAD", "--"),
        _git_bytes(project, "diff", "--binary", "--"),
    )


def _run_cli(
    atlas: Path,
    project: Path,
    *arguments: str,
    environment: dict[str, str],
    expected_returncode: int = 0,
    preserve_git_state: bool = False,
) -> subprocess.CompletedProcess[str]:
    command = [str(atlas), *arguments]
    before = _repository_state(project) if preserve_git_state else None
    result = subprocess.run(
        command,
        cwd=atlas.parent.parent,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    after = _repository_state(project) if preserve_git_state else None
    rendered = shlex.join(command)
    print(f"命令：{rendered}")
    print(f"退出码：{result.returncode}")
    if before != after:
        raise AssertionError(
            f"{rendered} 修改了测试仓库的 Git 状态：{before!r} -> {after!r}"
        )
    if result.returncode != expected_returncode:
        raise RuntimeError(
            f"命令退出码不符（预期 {expected_returncode}，实际 {result.returncode}）："
            f"{rendered}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _assert_contains(output: str, *expected: str) -> None:
    missing = [item for item in expected if item not in output]
    if missing:
        raise AssertionError(f"输出缺少 {missing!r}：\n{output}")


def _write_fixture(project: Path) -> None:
    app = project / "app"
    app.mkdir(parents=True)
    (app / "__init__.py").write_text('"""示例应用。"""\n', encoding="utf-8")
    (app / "core.py").write_text(
        "def normalize(value):\n    return value.strip().lower()\n",
        encoding="utf-8",
    )
    (app / "service.py").write_text(
        "from app.core import normalize\n\n"
        "def prepare(value):\n"
        "    return normalize(value)\n",
        encoding="utf-8",
    )
    (app / "api.py").write_text(
        "from app.service import prepare\n\n"
        "def endpoint(value):\n"
        "    return prepare(value)\n",
        encoding="utf-8",
    )
    (app / "obsolete.py").write_text(
        "def obsolete():\n    return None\n",
        encoding="utf-8",
    )


def _install_atlas(root: Path, environment: dict[str, str]) -> Path:
    distribution_directory = root / "distributions"
    _invoke(
        ["uv", "build", "--out-dir", str(distribution_directory)],
        cwd=REPOSITORY,
        environment=environment,
    )
    wheels = sorted(distribution_directory.glob("codebase_atlas-*.whl"))
    if len(wheels) != 1:
        raise AssertionError(f"预期构建一个 wheel，实际找到：{wheels!r}")

    virtual_environment = root / "venv"
    _invoke(
        [sys.executable, "-m", "venv", str(virtual_environment)],
        cwd=root,
        environment=environment,
    )
    windows = os.name == "nt"
    scripts = virtual_environment / ("Scripts" if windows else "bin")
    python = scripts / ("python.exe" if windows else "python")
    _invoke(
        [
            str(python),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--no-input",
            "--no-cache-dir",
            "--no-deps",
            str(wheels[0]),
        ],
        cwd=root,
        environment=environment,
    )
    atlas = scripts / ("atlas.exe" if windows else "atlas")
    if not atlas.is_file():
        raise AssertionError(f"安装后没有生成 CLI 入口：{atlas}")
    return atlas


def _run_query(
    atlas: Path,
    project: Path,
    index: Path,
    *,
    environment: dict[str, str],
    markdown: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    arguments = [
        "change-impact-query",
        "--repo",
        str(project),
        "--working-tree",
        "--atlas",
        str(index),
    ]
    if markdown is not None:
        arguments.extend(("--markdown", str(markdown)))
    return _run_cli(
        atlas,
        project,
        *arguments,
        environment=environment,
        preserve_git_state=True,
    )


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-worktree-impact-", dir=temporary_root
    ) as temporary:
        root = Path(temporary)
        if root == REPOSITORY:
            raise RuntimeError("临时工作目录不能是源码仓库根目录")

        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["UV_CACHE_DIR"] = str(root / "uv-cache")
        for variable in ("TMPDIR", "TEMP", "TMP"):
            environment[variable] = str(root)

        atlas = _install_atlas(root, environment)
        project = root / "fixture-repo"
        project.mkdir()
        _git(project, "init", "--quiet", "--template=")
        _git(project, "config", "user.name", "Atlas Smoke")
        _git(project, "config", "user.email", "atlas-smoke@example.invalid")
        _write_fixture(project)
        _git(project, "add", "--all")
        _git(project, "commit", "--quiet", "-m", "建立核心、服务和 API 调用关系")

        index = root / "atlas-index"
        _invoke(
            [str(atlas), "scan", str(project), "--out", str(index)],
            cwd=root,
            environment=environment,
        )
        if not (index / "index.json").is_file():
            raise AssertionError(f"scan 没有生成索引：{index / 'index.json'}")

        core = project / "app" / "core.py"
        core.write_text(
            core.read_text(encoding="utf-8").replace("lower()", "casefold()"),
            encoding="utf-8",
        )
        _git(project, "add", "app/core.py")
        core.write_text(
            core.read_text(encoding="utf-8").replace("casefold()", "upper()"),
            encoding="utf-8",
        )

        _git(project, "mv", "app/service.py", "app/checkout.py")
        (project / "app" / "obsolete.py").unlink()
        api = project / "app" / "api.py"
        api.write_text(
            api.read_text(encoding="utf-8").replace("app.service", "app.checkout"),
            encoding="utf-8",
        )

        staged_status = _git(
            project, "status", "--porcelain=v1", "--untracked-files=all"
        )
        _assert_contains(
            staged_status,
            "app/core.py",
            "app/service.py",
            "app/checkout.py",
            "app/obsolete.py",
        )
        if "app/api.py" not in staged_status:
            raise AssertionError(f"API 导入更新未出现在工作区状态中：\n{staged_status}")

        markdown = root / "reports" / "working-tree-impact.md"
        impact = _run_query(
            atlas,
            project,
            index,
            environment=environment,
            markdown=markdown,
        )
        if not markdown.is_file():
            raise AssertionError(f"change-impact-query 没有生成 Markdown：{markdown}")
        report = impact.stdout + markdown.read_text(encoding="utf-8")
        for path in (
            "app/core.py",
            "app/service.py",
            "app/checkout.py",
            "app/api.py",
            "app/obsolete.py",
        ):
            _assert_contains(report, path)
            if impact.stdout.count(f"变更影响查询：{path}") != 1:
                raise AssertionError(
                    f"{path} 应生成且只生成一份查询报告：\n{impact.stdout}"
                )
        _assert_contains(report, "app.api", "app.service", "未收录于现有 Atlas 索引")
        if "app.checkout" in report:
            raise AssertionError(
                f"现有索引未收录重命名后的模块，不应推断其依赖关系：\n{report}"
            )
        print(
            "已核对：暂存与未暂存的 core 去重、重命名前后路径、传递影响及 Git 状态不变。"
        )

        _git(project, "reset", "--hard", "HEAD")
        clean_status = _git(
            project, "status", "--porcelain=v1", "--untracked-files=all"
        )
        if clean_status:
            raise AssertionError(f"清理夹具后工作区仍有改动：\n{clean_status}")
        clean = _run_query(atlas, project, index, environment=environment)
        _assert_contains(clean.stdout, "当前工作区没有已跟踪文件的改动")

        non_git = root / "not-a-git-repository"
        non_git.mkdir()
        non_git_result = _run_cli(
            atlas,
            non_git,
            "change-impact-query",
            "--repo",
            str(non_git),
            "--working-tree",
            "--atlas",
            str(index),
            environment=environment,
            expected_returncode=2,
        )
        _assert_contains(
            non_git_result.stderr,
            "请确认 --repo 指向 Git 仓库目录",
            "git init",
        )

    print("已安装 CLI 的工作区影响查询冒烟通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
