"""在真实临时 Git 仓库中验证工作区改名、删除和混合改动查询。"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _run(
    command: list[str],
    *,
    cwd: Path | None = None,
    environment: dict[str, str] | None = None,
    binary: bool = False,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        cwd=cwd,
        env=environment,
        check=False,
        capture_output=True,
        text=not binary,
        encoding=None if binary else "utf-8",
        timeout=60,
    )


def _git(project: Path, *arguments: str, binary: bool = False) -> str | bytes:
    result = _run(["git", "-C", str(project), *arguments], binary=binary)
    if result.returncode:
        raise RuntimeError(result.stderr)
    return result.stdout


def _tree_digest(directory: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(directory.rglob("*")):
        relative = path.relative_to(directory)
        if relative.parts and relative.parts[0] == ".git":
            continue
        digest.update(relative.as_posix().encode("utf-8") + b"\0")
        if path.is_symlink():
            digest.update(b"symlink\0" + os.fsencode(os.readlink(path)))
        elif path.is_dir():
            digest.update(b"directory\0")
        elif path.is_file():
            digest.update(b"file\0" + path.read_bytes())
    return digest.hexdigest()


def _repository_state(project: Path) -> dict[str, str]:
    git_directory = Path(str(_git(project, "rev-parse", "--absolute-git-dir")).strip())
    index = git_directory / "index"
    return {
        "head": str(_git(project, "rev-parse", "HEAD")).strip(),
        "status": str(
            _git(project, "status", "--porcelain=v1", "--untracked-files=all")
        ).strip(),
        "index_entries": str(_git(project, "ls-files", "-s")).strip(),
        "index_sha256": hashlib.sha256(index.read_bytes()).hexdigest(),
        "staged_diff_sha256": hashlib.sha256(
            bytes(_git(project, "diff", "--cached", "--binary", "HEAD", binary=True))
        ).hexdigest(),
        "unstaged_diff_sha256": hashlib.sha256(
            bytes(_git(project, "diff", "--binary", binary=True))
        ).hexdigest(),
        "worktree_sha256": _tree_digest(project),
    }


def _assert_contains(output: str, *expected: str) -> None:
    missing = [value for value in expected if value not in output]
    if missing:
        raise AssertionError(f"输出缺少 {missing!r}：\n{output}")


def _write_fixture(project: Path) -> None:
    files = {
        "app/__init__.py": '"""工作区影响 smoke 夹具。"""\n',
        "app/core.py": "def deleted_dependency(value):\n    return value\n",
        "app/deleted_user.py": (
            "from app.core import deleted_dependency\n\n"
            "def use_deleted(value):\n    return deleted_dependency(value)\n"
        ),
        "app/调用 方.py": (
            "from app.core import deleted_dependency\n\n"
            "def 使用已删除依赖(value):\n    return deleted_dependency(value)\n"
        ),
        "app/rename_me.py": "def legacy_api(value):\n    return value\n",
        "app/rename_user.py": (
            "from app.rename_me import legacy_api\n\n"
            "def call_legacy(value):\n    return legacy_api(value)\n"
        ),
        "app/modified.py": "def work_target(value):\n    return value + 1\n",
        "app/modified_user.py": (
            "from app.modified import work_target\n\n"
            "def call_work(value):\n    return work_target(value)\n"
        ),
        "app/工作 空格.py": "def changed_local(value):\n    return value\n",
    }
    for relative, content in files.items():
        path = project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-worktree-rename-delete-", dir=temporary_root
    ) as temporary:
        root = Path(temporary)
        project = root / "fixture repo"
        project.mkdir()
        _git(project, "init", "--quiet", "--template=")
        _git(project, "config", "user.name", "Atlas Smoke")
        _git(project, "config", "user.email", "atlas-smoke@example.invalid")
        _write_fixture(project)
        _git(project, "add", "--all")
        _git(project, "commit", "--quiet", "-m", "建立影响查询基线")

        environment = os.environ.copy()
        environment["PYTHONPATH"] = os.pathsep.join(
            filter(
                None,
                (str(REPOSITORY / "src"), environment.get("PYTHONPATH")),
            )
        )
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        atlas_index = root / "head-index"
        scan_command = [
            sys.executable,
            "-m",
            "atlas",
            "scan",
            str(project),
            "--out",
            str(atlas_index),
        ]
        scan = _run(scan_command, cwd=REPOSITORY, environment=environment)
        if scan.returncode:
            raise RuntimeError(f"索引失败：\n{scan.stdout}\n{scan.stderr}")

        _git(project, "rm", "--", "app/core.py")
        _git(project, "mv", "--", "app/rename_me.py", "app/重命名 文件.py")
        (project / "app/modified.py").write_text(
            "def work_target(value):\n    return value + 2\n", encoding="utf-8"
        )
        (project / "app/工作 空格.py").write_text(
            "def changed_local(value):\n    return value.strip()\n",
            encoding="utf-8",
        )

        command = [
            sys.executable,
            "-m",
            "atlas",
            "change-impact-query",
            "--repo",
            str(project),
            "--working-tree",
            "--atlas",
            str(atlas_index),
        ]
        before = _repository_state(project)
        result = _run(command, cwd=REPOSITORY, environment=environment)
        after = _repository_state(project)
        if result.returncode:
            raise RuntimeError(
                f"查询失败（{result.returncode}）：\n{result.stdout}\n{result.stderr}"
            )
        if before != after:
            raise AssertionError(f"查询修改了 Git 工作区：{before!r} -> {after!r}")

        _assert_contains(
            result.stdout,
            "变更影响查询：app/core.py",
            "变更影响查询：app/rename_me.py",
            "变更影响查询：app/重命名 文件.py",
            "变更影响查询：app/modified.py",
            "变更影响查询：app/工作 空格.py",
            "app.core.deleted_dependency",
            "app.deleted_user.use_deleted（app/deleted_user.py:4）",
            "app.调用 方.使用已删除依赖（app/调用 方.py:4）",
            "app.rename_me.legacy_api",
            "app.rename_user.call_legacy（app/rename_user.py:4）",
            "app.modified_user.call_work（app/modified_user.py:4）",
            "直接调用方（2）",
            "该文件未收录于现有 Atlas 索引，无法分析：app/重命名 文件.py。",
        )
        expected_callers = (
            "app.deleted_user.use_deleted",
            "app.调用 方.使用已删除依赖",
            "app.rename_user.call_legacy",
            "app.modified_user.call_work",
        )
        _assert_contains(result.stdout, *expected_callers)
        if "app.重命名 文件.legacy_api" in result.stdout:
            raise AssertionError("不应把新旧重命名路径推断为同一符号")

        print("索引输出：")
        print(scan.stdout, end="")
        print("正式命令：" + " ".join(command))
        print("查询前状态：" + repr(before))
        print("正式命令完整输出：")
        print(result.stdout, end="")
        print("查询后状态：" + repr(after))
        print("查询前后 Git 状态、暂存差异、工作树和 HEAD 完全一致。")
        print("预期直接调用方：" + "、".join(expected_callers))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
