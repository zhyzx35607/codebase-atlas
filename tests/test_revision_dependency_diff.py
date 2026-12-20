from __future__ import annotations

import json
import subprocess
from pathlib import Path

from atlas.revision_dependency_diff import analyze_git, render_markdown, render_text


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def _write(repository: Path, relative: str, contents: str) -> None:
    path = repository / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents, encoding="utf-8")


def _commit(repository: Path, message: str) -> str:
    _git(repository, "add", "--all")
    _git(repository, "commit", "-qm", message)
    return _git(repository, "rev-parse", "HEAD")


def _repository(path: Path) -> tuple[Path, str]:
    path.mkdir()
    _git(path, "init", "-q")
    _git(path, "config", "user.name", "Atlas Fixture")
    _git(path, "config", "user.email", "fixture@example.invalid")
    _write(path, "app/__init__.py", "")
    _write(path, "app/old.py", "legacy = None\n")
    _write(path, "app/new.py", "fresh = None\n")
    _write(path, "app/shared.py", "shared = None\n")
    _write(
        path,
        "app/source.py",
        "from app.old import legacy\nimport app.shared\n",
    )
    return path, _commit(path, "base dependency graph")


def _edge_by_target(edges: list[dict], target: str) -> dict:
    matches = [edge for edge in edges if edge["target"]["id"] == target]
    assert len(matches) == 1
    return matches[0]


def test_analyze_git_reports_added_removed_edges_and_evidence_lines(
    tmp_path: Path,
) -> None:
    repository, base = _repository(tmp_path / "project")
    _write(
        repository,
        "app/source.py",
        "# import app.old is only a comment\n"
        "from app.new import fresh\n"
        "import app.shared\n",
    )
    head = _commit(repository, "replace one dependency and add a comment")

    report = analyze_git(repository, base=base, head=head)

    assert report["schema"] == "codebase-atlas.revision-dependency-diff.v1"
    assert [edge["target"]["id"] for edge in report["added"]] == ["app.new"]
    assert [edge["target"]["id"] for edge in report["removed"]] == ["app.old"]
    assert report["unanalyzed"] == []

    added = _edge_by_target(report["added"], "app.new")
    assert added["source"] == {"id": "app.source", "path": "app/source.py"}
    assert added["target"] == {"id": "app.new", "path": "app/new.py"}
    assert added["kinds"]
    assert added["evidence"] == [{"path": "app/source.py", "line": 2}]

    removed = _edge_by_target(report["removed"], "app.old")
    assert removed["source"] == {"id": "app.source", "path": "app/source.py"}
    assert removed["target"] == {"id": "app.old", "path": "app/old.py"}
    assert removed["kinds"]
    assert removed["evidence"] == [{"path": "app/source.py", "line": 1}]

    text = render_text(report)
    markdown = render_markdown(report)
    assert "app.new" in text and "app.old" in text
    assert "app.new" in markdown and "app.old" in markdown


def test_analyze_git_ignores_comment_only_changes(tmp_path: Path) -> None:
    repository, base = _repository(tmp_path / "project")
    _write(
        repository,
        "app/source.py",
        "# import app.new is only a comment\n"
        "from app.old import legacy\n"
        "import app.shared\n",
    )
    head = _commit(repository, "add a comment resembling an import")

    report = analyze_git(repository, base=base, head=head)

    assert report["added"] == []
    assert report["removed"] == []
    assert report["unanalyzed"] == []


def test_analyze_git_reports_syntax_error_as_unanalyzed(tmp_path: Path) -> None:
    repository, base = _repository(tmp_path / "project")
    _write(repository, "app/broken.py", "import app.old\n")
    _commit(repository, "add parseable module")
    parseable_head = _git(repository, "rev-parse", "HEAD")

    _write(repository, "app/broken.py", "def broken(:\n    pass\n")
    head = _commit(repository, "make one module unparsable")

    report = analyze_git(repository, base=parseable_head, head=head)

    assert report["schema"] == "codebase-atlas.revision-dependency-diff.v1"
    assert report["unanalyzed"]
    assert "app/broken.py" in json.dumps(report["unanalyzed"])
    assert not any(
        edge["source"]["id"] == "app.broken" and edge["target"]["id"] == "app.old"
        for edge in report["removed"]
    )


def test_analyze_git_reports_unsupported_sources_and_suppresses_renamed_edges(
    tmp_path: Path,
) -> None:
    repository, base = _repository(tmp_path / "project")
    _git(repository, "rm", "-q", "app/source.py")
    _write(repository, "app/source.go", "package app\n")
    _write(repository, "app/tool.java", "class Tool {}\n")
    head = _commit(repository, "move indexed source to unsupported languages")

    report = analyze_git(repository, base=base, head=head)

    assert report["added"] == []
    assert report["removed"] == []
    unsupported = {
        item["path"]
        for item in report["unanalyzed"]
        if item["revision"] == "head"
        and item["reason"].startswith("unsupported_language:")
    }
    assert unsupported == {"app/source.go", "app/tool.java"}


def test_analyze_git_suppresses_edges_for_renamed_unanalyzed_source(
    tmp_path: Path,
) -> None:
    repository, base = _repository(tmp_path / "project")
    (repository / "app/handlers").mkdir()
    _git(repository, "mv", "app/source.py", "app/handlers/orders.go")
    _write(
        repository,
        "app/handlers/orders.go",
        "package handlers\nfrom app.old import legacy\nimport app.shared\n",
    )
    head = _commit(repository, "move dependency source to Go")

    assert _git(
        repository,
        "diff",
        "--name-status",
        "--find-renames",
        base,
        head,
    ).startswith("R")

    report = analyze_git(repository, base=base, head=head)

    assert report["added"] == []
    assert report["removed"] == []
    assert any(
        item["revision"] == "head" and item["path"] == "app/handlers/orders.go"
        for item in report["unanalyzed"]
    )


def test_analyze_git_keeps_edges_removed_by_deleted_source(tmp_path: Path) -> None:
    repository, base = _repository(tmp_path / "project")
    _git(repository, "rm", "-q", "app/source.py")
    head = _commit(repository, "delete dependency source")

    report = analyze_git(repository, base=base, head=head)

    assert {edge["target"]["id"] for edge in report["removed"]} == {
        "app.old",
        "app.shared",
    }
