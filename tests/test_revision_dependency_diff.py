from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from atlas import revision_dependency_diff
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


def _assert_git_rename(
    repository: Path, base: str, head: str, old_path: str, new_path: str
) -> None:
    status, *paths = _git(
        repository, "diff", "--name-status", "--find-renames", base, head
    ).split("\t")
    assert status.startswith("R")
    assert paths == [old_path, new_path]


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

    report = analyze_git(repository, base="HEAD~1", head="HEAD")

    assert report["schema"] == "codebase-atlas.revision-dependency-diff.v1"
    assert (report["base"], report["head"]) == ("HEAD~1", "HEAD")
    assert (report["base_revision"], report["head_revision"]) == (base, head)
    assert [edge["target"]["id"] for edge in report["added"]] == ["app.new"]
    assert [edge["target"]["id"] for edge in report["removed"]] == ["app.old"]
    assert report["unanalyzed"] == []

    added = _edge_by_target(report["added"], "app.new")
    assert added["source"] == {"id": "app.source", "path": "app/source.py"}
    assert added["target"] == {"id": "app.new", "path": "app/new.py"}
    assert added["kinds"] == ["import"]
    assert added["evidence"] == [{"path": "app/source.py", "line": 2}]

    removed = _edge_by_target(report["removed"], "app.old")
    assert removed["source"] == {"id": "app.source", "path": "app/source.py"}
    assert removed["target"] == {"id": "app.old", "path": "app/old.py"}
    assert removed["kinds"] == ["import"]
    assert removed["evidence"] == [{"path": "app/source.py", "line": 1}]

    text = render_text(report)
    markdown = render_markdown(report)
    assert "app.new" in text and "app.old" in text
    assert "app.new" in markdown and "app.old" in markdown
    assert "app/source.py:1" in text and "app/source.py:2" in text
    assert "`app/source.py:1`" in markdown and "`app/source.py:2`" in markdown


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
    repository, _ = _repository(tmp_path / "project")
    _write(repository, "app/broken.py", "import app.old\n")
    base = _commit(repository, "add parseable module")

    _write(repository, "app/broken.py", "def broken(:\n    pass\n")
    head = _commit(repository, "make one module unparsable")

    report = analyze_git(repository, base=base, head=head)

    assert report["added"] == []
    assert report["removed"] == []
    [entry] = report["unanalyzed"]
    assert entry["revision"] == "head"
    assert entry["path"] == "app/broken.py"
    assert entry["reason"].startswith("parse_error: SyntaxError at line 1: ")


def test_analyze_git_reports_unsupported_sources_and_suppresses_renamed_edges(
    tmp_path: Path,
) -> None:
    repository, base = _repository(tmp_path / "project")
    _git(repository, "rm", "-q", "app/source.py")
    _write(repository, "app/source.go", "package app\n")
    _write(repository, "app/tool.java", "class Tool {}\n")
    _write(repository, "node_modules/ignored.go", "package ignored\n")
    _write(repository, "node_modules/ignored.py", "def broken(:\n    pass\n")
    _write(repository, "app/notes.txt", "import app.old\n")
    head = _commit(repository, "move indexed source to unsupported languages")

    report = analyze_git(repository, base=base, head=head)

    assert report["added"] == []
    assert report["removed"] == []
    assert report["unanalyzed"] == [
        {
            "revision": "head",
            "path": "app/source.go",
            "reason": "unsupported_language: .go",
        },
        {
            "revision": "head",
            "path": "app/tool.java",
            "reason": "unsupported_language: .java",
        },
    ]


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

    _assert_git_rename(
        repository, base, head, "app/source.py", "app/handlers/orders.go"
    )

    report = analyze_git(repository, base=base, head=head)

    assert report["added"] == []
    assert report["removed"] == []
    assert any(
        item["revision"] == "head" and item["path"] == "app/handlers/orders.go"
        for item in report["unanalyzed"]
    )


def test_analyze_git_reports_a_renamed_source_omitted_from_the_index(
    tmp_path: Path,
) -> None:
    repository, base = _repository(tmp_path / "project")
    _git(repository, "mv", "app/source.py", "app/renamed.PY")
    head = _commit(repository, "rename source to uppercase extension")

    _assert_git_rename(repository, base, head, "app/source.py", "app/renamed.PY")
    report = analyze_git(repository, base=base, head=head)

    assert report["added"] == []
    assert report["removed"] == []
    [entry] = report["unanalyzed"]
    assert entry["revision"] == "head"
    assert entry["path"] == "app/renamed.PY"
    assert entry["reason"].startswith("not_indexed: ")


@pytest.mark.parametrize("missing_side", ["base", "head"])
def test_analyze_git_reports_a_tracked_source_omitted_from_the_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing_side: str
) -> None:
    repository, base = _repository(tmp_path / "project")
    with (repository / "app/source.py").open("a", encoding="utf-8") as source:
        source.write("# comment\n")
    head = _commit(repository, "add a comment to the tracked source")
    missing_revision = base if missing_side == "base" else head
    index_revision = revision_dependency_diff._index_revision

    def index_without_source(repo: Path, revision: str, parent: Path) -> dict[str, Any]:
        index = index_revision(repo, revision, parent)
        if revision == missing_revision:
            index["modules"] = [
                module
                for module in index["modules"]
                if module["path"] != "app/source.py"
            ]
        return index

    monkeypatch.setattr(
        revision_dependency_diff, "_index_revision", index_without_source
    )
    report = analyze_git(repository, base=base, head=head)

    assert report["added"] == []
    assert report["removed"] == []
    [entry] = report["unanalyzed"]
    assert entry["revision"] == missing_side
    assert entry["path"] == "app/source.py"
    assert entry["reason"].startswith("not_indexed: ")


def test_analyze_git_suppresses_edges_for_renamed_source_with_syntax_error(
    tmp_path: Path,
) -> None:
    repository, base = _repository(tmp_path / "project")
    _git(repository, "mv", "app/source.py", "app/renamed.py")
    renamed = repository / "app/renamed.py"
    with renamed.open("a", encoding="utf-8") as source:
        source.write("def broken(:\n    pass\n")
    head = _commit(repository, "rename source and introduce a syntax error")

    _assert_git_rename(repository, base, head, "app/source.py", "app/renamed.py")
    report = analyze_git(repository, base=base, head=head)

    assert report["added"] == []
    assert report["removed"] == []
    [entry] = report["unanalyzed"]
    assert entry["revision"] == "head"
    assert entry["path"] == "app/renamed.py"
    assert entry["reason"].startswith("parse_error: SyntaxError at line 3: ")


def test_analyze_git_keeps_edge_changes_with_an_unchanged_unsupported_sibling(
    tmp_path: Path,
) -> None:
    repository, _ = _repository(tmp_path / "project")
    _write(repository, "app/source.go", "package app\n")
    base = _commit(repository, "add a Go source alongside Python")
    _write(
        repository, "app/source.py", "from app.new import fresh\nimport app.shared\n"
    )
    head = _commit(repository, "replace a Python dependency")

    report = analyze_git(repository, base=base, head=head)

    assert [edge["target"]["id"] for edge in report["added"]] == ["app.new"]
    assert [edge["target"]["id"] for edge in report["removed"]] == ["app.old"]
    assert report["unanalyzed"] == [
        {
            "revision": side,
            "path": "app/source.go",
            "reason": "unsupported_language: .go",
        }
        for side in ("base", "head")
    ]


@pytest.mark.parametrize("unchanged_sibling", [False, True])
def test_analyze_git_keeps_edges_removed_by_deleted_source(
    tmp_path: Path, unchanged_sibling: bool
) -> None:
    repository, base = _repository(tmp_path / "project")
    if unchanged_sibling:
        _write(repository, "app/source.go", "package app\n")
        base = _commit(repository, "add a Go source alongside Python")
    _git(repository, "rm", "-q", "app/source.py")
    head = _commit(repository, "delete dependency source")

    report = analyze_git(repository, base=base, head=head)

    assert report["added"] == []
    assert {edge["target"]["id"] for edge in report["removed"]} == {
        "app.old",
        "app.shared",
    }
