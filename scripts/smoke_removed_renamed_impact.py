"""在临时 Git 仓库中验证删除与重命名的工作区影响分析。"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _git(project: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(project), *arguments],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
    )
    return result.stdout.strip()


def _git_bytes(project: Path, *arguments: str) -> bytes:
    result = subprocess.run(
        ["git", "-C", str(project), *arguments],
        check=True,
        capture_output=True,
        env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
    )
    return result.stdout


def _tree_digest(directory: Path) -> str:
    digest = hashlib.sha256()

    def visit(current: Path) -> None:
        for entry in sorted(os.scandir(current), key=lambda item: item.name):
            path = Path(entry.path)
            relative = path.relative_to(directory).as_posix()
            if relative == ".git" or relative.startswith(".git/"):
                continue
            digest.update(os.fsencode(relative) + b"\0")
            if entry.is_symlink():
                digest.update(b"symlink\0" + os.fsencode(os.readlink(path)))
            elif entry.is_dir(follow_symlinks=False):
                digest.update(b"directory\0")
                visit(path)
            elif entry.is_file(follow_symlinks=False):
                digest.update(b"file\0" + path.read_bytes())
            else:
                digest.update(b"other\0")
            digest.update(b"\0")

    visit(directory)
    return digest.hexdigest()


def _repository_state(project: Path) -> dict[str, str]:
    git_directory = Path(_git(project, "rev-parse", "--absolute-git-dir"))
    index_path = git_directory / "index"
    staged = _git_bytes(project, "diff", "--cached", "--binary", "HEAD", "--")
    unstaged = _git_bytes(project, "diff", "--binary", "--")
    return {
        "head": _git(project, "rev-parse", "HEAD"),
        "status": _git(project, "status", "--porcelain=v1", "--untracked-files=all"),
        "index": _git(project, "ls-files", "-s"),
        "index_sha256": hashlib.sha256(index_path.read_bytes()).hexdigest(),
        "staged_sha256": hashlib.sha256(staged).hexdigest(),
        "unstaged_sha256": hashlib.sha256(unstaged).hexdigest(),
        "working_tree_sha256": _tree_digest(project),
    }


def _assert_unchanged_before_after(
    project: Path,
    atlas_index: Path,
    command: list[str],
    environment: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    before = _repository_state(project)
    atlas_before = _tree_digest(atlas_index)
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    after = _repository_state(project)
    atlas_after = _tree_digest(atlas_index)
    if after != before:
        raise AssertionError(
            f"{' '.join(command)} 修改了测试仓库状态：{before!r} -> {after!r}"
        )
    if atlas_after != atlas_before:
        raise AssertionError(f"{' '.join(command)} 修改了旧侧 Atlas 索引")
    if result.returncode:
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _assert_contains(output: str, *expected: str) -> None:
    missing = [item for item in expected if item not in output]
    if missing:
        raise AssertionError(f"影响报告缺少 {missing!r}：\n{output}")


def _assert_excludes(output: str, *unexpected: str) -> None:
    present = [item for item in unexpected if item in output]
    if present:
        raise AssertionError(f"影响报告不应包含 {present!r}：\n{output}")


def _run_cli(
    project: Path,
    atlas_index: Path,
    scope: str,
    environment: dict[str, str],
    markdown: Path | None = None,
) -> tuple[str, str]:
    command = [
        sys.executable,
        "-m",
        "atlas",
        "working-tree-impact",
        "--repo",
        str(project),
        "--scope",
        scope,
        "--atlas",
        str(atlas_index),
    ]
    if markdown is not None:
        if project.resolve() in markdown.resolve().parents:
            raise AssertionError("Markdown 报告必须写在测试仓库外")
        command.extend(("--output", str(markdown)))
    result = _assert_unchanged_before_after(project, atlas_index, command, environment)
    markdown_text = markdown.read_text(encoding="utf-8") if markdown else ""
    return result.stdout, markdown_text


def _write_fixture(project: Path) -> None:
    app = project / "app"
    app.mkdir(parents=True)
    (app / "__init__.py").write_text('"""Smoke fixture."""\n', encoding="utf-8")
    (app / "removed.py").write_text(
        'def removed_entry(value):\n    return value + "removed"\n',
        encoding="utf-8",
    )
    (app / "removed_user.py").write_text(
        "from app.removed import removed_entry\n\n"
        "def use_removed(value):\n    return removed_entry(value)\n",
        encoding="utf-8",
    )
    (app / "rename_target.py").write_text(
        'def legacy_endpoint():\n    return "legacy"\n', encoding="utf-8"
    )
    (app / "rename_user.py").write_text(
        "from app.rename_target import legacy_endpoint\n\n"
        "def call_legacy():\n    return legacy_endpoint()\n",
        encoding="utf-8",
    )
    (app / "unstaged_removed.py").write_text(
        "def staged_baseline_entry(value):\n    return value + 2\n",
        encoding="utf-8",
    )
    (app / "unstaged_user.py").write_text(
        "from app.unstaged_removed import staged_baseline_entry\n\n"
        "def use_staged_baseline(value):\n"
        "    return staged_baseline_entry(value)\n",
        encoding="utf-8",
    )
    (app / "unstaged_rename.py").write_text(
        'def prior_endpoint():\n    return "before"\n', encoding="utf-8"
    )
    (app / "unstaged_rename_user.py").write_text(
        "from app.unstaged_rename import prior_endpoint\n\n"
        "def call_prior():\n    return prior_endpoint()\n",
        encoding="utf-8",
    )


def _scan(
    project: Path,
    destination: Path,
    environment: dict[str, str],
    state_project: Path | None = None,
) -> None:
    command = [
        sys.executable,
        "-m",
        "atlas",
        "scan",
        str(project),
        "--out",
        str(destination),
    ]
    guarded_project = state_project or project
    before = _repository_state(guarded_project)
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if _repository_state(guarded_project) != before:
        raise AssertionError(f"{' '.join(command)} 修改了待扫描仓库")
    if result.returncode:
        raise RuntimeError(
            f"索引命令失败（{result.returncode}）：{' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    if not (destination / "index.json").is_file():
        raise AssertionError(f"没有生成 Atlas 索引：{destination / 'index.json'}")


def _snapshot_index(
    project: Path, snapshot: Path, atlas_index: Path, environment: dict[str, str]
) -> None:
    snapshot.mkdir()
    _git(project, "checkout-index", "--all", f"--prefix={snapshot}/")
    _scan(snapshot, atlas_index, environment, state_project=project)


def _assert_deletion_and_rename(text: str, markdown: str, prefix: str) -> None:
    _assert_contains(
        text,
        f"{prefix}removed.py（D；",
        f"{prefix}rename_target.py（D；",
        f"{prefix}renamed_target.py（A；",
        "app.removed.removed_entry",
        'return value + "removed"',
        "app.removed_user.use_removed",
        "app.rename_target.legacy_endpoint",
        "app.rename_user.call_legacy",
        "该文件未出现在现有 Atlas 索引中，无法映射符号。",
    )
    _assert_contains(
        markdown,
        f"`{prefix}removed.py`（D；",
        f"`{prefix}rename_target.py`（D；",
        f"`{prefix}renamed_target.py`（A；",
        "`app.removed.removed_entry`",
        "`app.removed_user.use_removed`",
        "`app.rename_target.legacy_endpoint`",
        "`app.rename_user.call_legacy`",
    )
    _assert_excludes(
        text + markdown,
        "app.renamed_target.legacy_endpoint",
        "app.renamed_target.renamed_endpoint",
    )


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-removed-renamed-impact-", dir=temporary_root
    ) as temporary:
        root = Path(temporary)
        project = root / "fixture-repo"
        project.mkdir()
        _git(project, "init", "--quiet", "--template=")
        _git(project, "config", "user.name", "Atlas Smoke")
        _git(project, "config", "user.email", "atlas-smoke@example.invalid")
        _write_fixture(project)
        _git(project, "add", "--all")
        _git(project, "commit", "--quiet", "-m", "建立删除与重命名基线")

        environment = os.environ.copy()
        source_path = str(REPOSITORY / "src")
        environment["PYTHONPATH"] = os.pathsep.join(
            filter(None, (source_path, environment.get("PYTHONPATH")))
        )
        environment["PYTHONDONTWRITEBYTECODE"] = "1"

        head_index = root / "atlas-head-index"
        _scan(project, head_index, environment)
        head_digest = _tree_digest(head_index)

        _git(project, "rm", "--", "app/removed.py")
        _git(project, "mv", "app/rename_target.py", "app/renamed_target.py")
        staged_markdown = root / "reports" / "staged-impact.md"
        staged_text, staged_report = _run_cli(
            project, head_index, "staged", environment, staged_markdown
        )
        _assert_deletion_and_rename(staged_text, staged_report, "app/")
        if _tree_digest(head_index) != head_digest:
            raise AssertionError("staged 分析修改了 HEAD 旧侧 Atlas 索引")

        _git(project, "reset", "--hard", "HEAD")
        unstaged_removed = project / "app" / "unstaged_removed.py"
        unstaged_removed.write_text(
            "# staged baseline\n\n"
            "def staged_baseline_entry(value):\n"
            '    return value + "staged"\n',
            encoding="utf-8",
        )
        unstaged_user = project / "app" / "unstaged_user.py"
        unstaged_user.write_text(
            "# staged caller baseline\n\n"
            "from app.unstaged_removed import staged_baseline_entry\n\n"
            "def use_staged_baseline(value):\n"
            "    return staged_baseline_entry(value)\n",
            encoding="utf-8",
        )
        _git(project, "add", "--", "app/unstaged_removed.py", "app/unstaged_user.py")
        staged_snapshot = root / "staged-baseline"
        unstaged_index = root / "atlas-staged-index"
        _snapshot_index(project, staged_snapshot, unstaged_index, environment)
        unstaged_digest = _tree_digest(unstaged_index)

        unstaged_removed.unlink()
        renamed_path = project / "app" / "unstaged_renamed.py"
        (project / "app" / "unstaged_rename.py").rename(renamed_path)
        _git(project, "add", "-N", "--", "app/unstaged_renamed.py")
        unstaged_markdown = root / "reports" / "unstaged-impact.md"
        unstaged_text, unstaged_report = _run_cli(
            project, unstaged_index, "unstaged", environment, unstaged_markdown
        )
        _assert_contains(
            unstaged_text,
            "app/unstaged_removed.py（D；",
            "app/unstaged_rename.py（D；",
            "app/unstaged_renamed.py（A；",
            "app.unstaged_removed.staged_baseline_entry（app/unstaged_removed.py:3",
            'return value + "staged"',
            "app.unstaged_user.use_staged_baseline（app/unstaged_user.py:6）",
            "app.unstaged_rename.prior_endpoint",
            "app.unstaged_rename_user.call_prior",
        )
        _assert_contains(
            unstaged_report,
            "`app/unstaged_removed.py`（D；",
            "`app/unstaged_rename.py`（D；",
            "`app/unstaged_renamed.py`（A；",
            "`app.unstaged_removed.staged_baseline_entry`",
            'return value + "staged"',
            "`app.unstaged_user.use_staged_baseline`（`app/unstaged_user.py:6`）",
            "`app.unstaged_rename.prior_endpoint`",
        )
        _assert_excludes(
            unstaged_text + unstaged_report,
            "return value + 2",
            "app.unstaged_renamed.prior_endpoint",
        )
        if _tree_digest(unstaged_index) != unstaged_digest:
            raise AssertionError("unstaged 分析修改了暂存区旧侧 Atlas 索引")
        if _tree_digest(head_index) != head_digest:
            raise AssertionError("分析过程修改了 HEAD 旧侧 Atlas 索引")

    print(
        "删除与重命名影响冒烟通过：已核对 staged/unstaged 旧侧索引、"
        "D+A 路径、静态直接调用方、Markdown 输出及仓库状态保持。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
