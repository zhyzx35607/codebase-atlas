from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPOSITORY = Path(__file__).resolve().parents[1]


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def _write(repository: Path, files: dict[str, str]) -> None:
    for relative, contents in files.items():
        path = repository / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding="utf-8")


def _commit(repository: Path, message: str) -> str:
    _git(repository, "add", "--all")
    _git(repository, "commit", "-qm", message)
    return _git(repository, "rev-parse", "HEAD")


def _repository(path: Path, files: dict[str, str] | None = None) -> Path:
    path.mkdir()
    _git(path, "init", "-q")
    _git(path, "config", "user.name", "Atlas Fixture")
    _git(path, "config", "user.email", "fixture@example.invalid")
    _write(
        path,
        {
            ".gitignore": ".atlas/\n",
            "app/__init__.py": "",
            "app/core.py": "def selected():\n    return 1\n",
            "app/service.py": (
                "from app.core import selected\n\n"
                "def prepare():\n    return selected()\n"
            ),
            "app/api.py": (
                "from app.service import prepare\n\n"
                "def endpoint():\n    return prepare()\n"
            ),
            "app/alternate.py": "def selected():\n    return 0\n",
            "app/orphan.py": "def unrelated():\n    return None\n",
            **(files or {}),
        },
    )
    _commit(path, "建立模块依赖测试仓库")
    return path


def _run(*arguments: str, cwd: Path = REPOSITORY) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    pythonpath = [str(REPOSITORY)]
    if environment.get("PYTHONPATH"):
        pythonpath.append(environment["PYTHONPATH"])
    environment["PYTHONPATH"] = os.pathsep.join(pythonpath)
    return subprocess.run(
        [sys.executable, "-m", "atlas", "impact", *arguments],
        cwd=cwd,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def _report(*arguments: str, cwd: Path = REPOSITORY) -> dict[str, Any]:
    result = _run(*arguments, cwd=cwd)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _impact_paths(report: dict[str, Any]) -> dict[tuple[str, str], list[str]]:
    paths = {
        (impact["module"]["id"], impact["changed_module"]): impact["path"]
        for impact in report["impacts"]
    }
    assert len(paths) == len(report["impacts"])
    return paths


def _worktree_files(repository: Path) -> dict[str, bytes]:
    return {
        path.relative_to(repository).as_posix(): path.read_bytes()
        for path in repository.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(repository).parts
    }


def test_git_impact_scans_target_commit_without_reading_or_mutating_workspace(
    tmp_path: Path,
) -> None:
    project = _repository(tmp_path / "project")
    base = _git(project, "rev-parse", "HEAD")
    _write(project, {"app/core.py": "def selected():\n    return 2\n"})
    target = _commit(project, "修改目标提交的核心模块")
    _write(
        project,
        {
            "app/service.py": (
                "from app.alternate import selected\n\n"
                "def prepare():\n    return selected()\n"
            )
        },
    )
    checkout = _commit(project, "在当前提交中改用其他依赖")
    _write(project, {"app/core.py": "def selected():\n    return 3\n"})
    _git(project, "add", "app/core.py")
    _write(
        project,
        {
            "app/core.py": "def selected():\n    return 4\n",
            "app/untracked.py": "import app.core\n",
            ".atlas/index.json": "这不是有效的 Atlas 索引",
            ".atlas/source_root.txt": "不存在的源码根目录\n",
        },
    )
    status_before = _git(project, "status", "--porcelain=v1", "--untracked-files=all")
    index_before = (project / ".git/index").read_bytes()
    files_before = _worktree_files(project)

    report = _report(str(project), "--base", base, "--head", target, "--format", "json")

    assert report["changed_files"] == ["app/core.py"]
    assert [module["id"] for module in report["changed_modules"]] == ["app.core"]
    assert report["unmatched_files"] == []
    assert _impact_paths(report) == {
        ("app.service", "app.core"): ["app.service", "app.core"],
        ("app.api", "app.core"): ["app.api", "app.service", "app.core"],
    }
    assert _git(project, "rev-parse", "HEAD") == checkout
    assert (
        _git(project, "status", "--porcelain=v1", "--untracked-files=all")
        == status_before
    )
    assert (project / ".git/index").read_bytes() == index_before
    assert _worktree_files(project) == files_before


def test_git_impact_retains_deleted_and_unsupported_paths_without_inventing_modules(
    tmp_path: Path,
) -> None:
    project = _repository(
        tmp_path / "project",
        {
            "app/deleted.py": "def removed():\n    return None\n",
            "README.md": "原始说明\n",
            "app/data.json": '{"value": 1}\n',
        },
    )
    base = _git(project, "rev-parse", "HEAD")
    (project / "app/deleted.py").unlink()
    _write(
        project,
        {"README.md": "更新说明\n", "app/data.json": '{"value": 2}\n'},
    )
    _commit(project, "删除源码并修改非模块文件")

    report = _report(
        "--root", str(project), "--base", base, "--head", "HEAD", "--format", "json"
    )

    assert report["changed_files"] == ["README.md", "app/data.json", "app/deleted.py"]
    assert report["deleted_files"] == ["app/deleted.py"]
    assert report["unmatched_files"] == ["README.md", "app/data.json"]
    assert report["changed_modules"] == []
    assert report["impacts"] == []
    assert not (project / ".atlas").exists()


def test_git_impact_tracks_each_changed_module_through_cycles_only_once(
    tmp_path: Path,
) -> None:
    project = _repository(
        tmp_path / "project",
        {
            "app/first.py": "import app.second\nimport app.left\n",
            "app/second.py": "import app.first\nimport app.right\n",
            "app/consumer.py": "import app.first\n",
            "app/left.py": "import app.foundation\n\nVALUE = 1\n",
            "app/right.py": "VALUE = 1\n",
            "app/foundation.py": "VALUE = 0\n",
        },
    )
    base = _git(project, "rev-parse", "HEAD")
    _write(
        project,
        {
            "app/left.py": "import app.foundation\n\nVALUE = 2\n",
            "app/right.py": "VALUE = 2\n",
        },
    )
    _commit(project, "同时修改循环依赖链的两个目标模块")

    report = _report(str(project), "--base", base, "--head", "HEAD", "--json")

    assert report["changed_files"] == ["app/left.py", "app/right.py"]
    assert [module["id"] for module in report["changed_modules"]] == [
        "app.left",
        "app.right",
    ]
    assert _impact_paths(report) == {
        ("app.first", "app.left"): ["app.first", "app.left"],
        ("app.second", "app.left"): ["app.second", "app.first", "app.left"],
        ("app.consumer", "app.left"): ["app.consumer", "app.first", "app.left"],
        ("app.second", "app.right"): ["app.second", "app.right"],
        ("app.first", "app.right"): ["app.first", "app.second", "app.right"],
        ("app.consumer", "app.right"): [
            "app.consumer",
            "app.first",
            "app.second",
            "app.right",
        ],
    }
    assert all(
        len(impact["path"]) == len(set(impact["path"])) for impact in report["impacts"]
    )


def test_git_impact_compares_head_from_git_root_and_reports_empty_diff(
    tmp_path: Path,
) -> None:
    project = _repository(tmp_path / "project")
    base = _git(project, "rev-parse", "HEAD")
    _write(project, {"app/core.py": "def selected():\n    return 2\n"})
    head = _commit(project, "修改默认目标版本")

    report = _report("--base", base, "--head", "HEAD", "--json", cwd=project / "app")
    empty = _report("--base", head, "--head", "HEAD", "--json", cwd=project / "app")

    assert report["changed_files"] == ["app/core.py"]
    assert ("app.api", "app.core") in _impact_paths(report)
    for key in ("changed_files", "changed_modules", "unmatched_files", "impacts"):
        assert empty[key] == []
    assert not (project / ".atlas").exists()


def test_git_impact_compares_head_with_staged_and_unstaged_worktree_changes(
    tmp_path: Path,
) -> None:
    project = _repository(tmp_path / "project")
    base = _git(project, "rev-parse", "HEAD")

    _write(project, {"app/core.py": "def selected():\n    return 2\n"})
    _git(project, "add", "app/core.py")
    _write(
        project,
        {
            "app/service.py": (
                "from app.core import selected\n\n"
                "def prepare():\n    return selected() + 1\n"
            ),
            "app/new.py": "def added():\n    return None\n",
        },
    )
    (project / "app/orphan.py").unlink()
    (project / "app/alternate.py").rename(project / "app/relocated.py")
    _git(project, "add", "-A", "--", "app/alternate.py", "app/relocated.py")

    status = _git(project, "status", "--porcelain=v1", "--untracked-files=all")
    assert "M  app/core.py" in status
    assert " M app/service.py" in status
    assert "?? app/new.py" in status

    report = _report(str(project), "--base", "HEAD", "--format", "json")

    assert report["base_revision"] == base
    assert report["head"] == "当前工作区"
    assert report["head_revision"] is None
    assert report["files"] == [
        {"status": "D", "path": "app/alternate.py"},
        {"status": "M", "path": "app/core.py"},
        {"status": "A", "path": "app/new.py"},
        {"status": "D", "path": "app/orphan.py"},
        {"status": "A", "path": "app/relocated.py"},
        {"status": "M", "path": "app/service.py"},
    ]
    assert report["deleted_files"] == ["app/alternate.py", "app/orphan.py"]
    assert _impact_paths(report) == {
        ("app.service", "app.core"): ["app.service", "app.core"],
        ("app.api", "app.core"): ["app.api", "app.service", "app.core"],
        ("app.api", "app.service"): ["app.api", "app.service"],
    }


@pytest.mark.parametrize(
    ("arguments", "diagnostic"),
    [
        (("--base", "missing-base-ref", "--head", "HEAD"), "missing-base-ref"),
        (("--base", "HEAD", "--head", "missing-head-ref"), "missing-head-ref"),
        (("--head", "HEAD"), "--base"),
    ],
)
def test_git_impact_rejects_bad_revisions_without_writing_reports(
    tmp_path: Path, arguments: tuple[str, ...], diagnostic: str
) -> None:
    project = _repository(tmp_path / "project")
    output = tmp_path / "reports" / "impact.json"
    files_before = _worktree_files(project)

    result = _run(str(project), *arguments, "--format", "json", "--output", str(output))

    assert result.returncode != 0
    assert diagnostic in result.stderr
    assert any("\u4e00" <= character <= "\u9fff" for character in result.stderr)
    assert "Traceback" not in result.stderr
    assert not output.exists()
    assert _worktree_files(project) == files_before


@pytest.mark.parametrize("legacy", [False, True])
def test_git_impact_preserves_symbol_first_and_legacy_symbol_queries(
    tmp_path: Path, legacy: bool
) -> None:
    project = _repository(tmp_path / "project")
    arguments = (
        (str(project), "--symbol", "app.core.selected")
        if legacy
        else ("app.core.selected", "--root", str(project))
    )

    report = _report(*arguments, "--format", "json")

    assert report["symbol"]["name"] == "selected"
    assert report["symbol"]["path"] == "app/core.py"
    assert "prepare" in {caller["name"] for caller in report["callers"]}
    assert not (project / ".atlas").exists()
