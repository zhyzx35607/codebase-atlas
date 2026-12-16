from __future__ import annotations

import json
from pathlib import Path

import pytest

from atlas.symbol_search import search
from codebase_atlas.cli import main
from codebase_atlas.indexer import incremental_index, scan


def _symbol(index: dict[str, object], name: str) -> dict[str, object]:
    return next(symbol for symbol in index["symbols"] if symbol["name"] == name)


def test_incremental_refresh_adds_updates_and_removes_queryable_symbols(
    tmp_path: Path,
    capsys,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "catalog.py").write_text(
        "def obsolete_lookup():\n    return 'old'\n\n"
        "def existing_lookup():\n    return 'before'\n",
        encoding="utf-8",
    )
    (project / "archive.py").write_text(
        "def removed_endpoint():\n    return 'archived'\n",
        encoding="utf-8",
    )
    (project / "stable.py").write_text(
        "def stable_lookup():\n    return 'same'\n",
        encoding="utf-8",
    )

    atlas = tmp_path / "atlas"
    scan(project, atlas)

    (project / "catalog.py").write_text(
        "def fresh_lookup():\n    return 'new name'\n\n"
        "def existing_lookup():\n    return 'after'\n",
        encoding="utf-8",
    )
    (project / "new_module.py").write_text(
        "def newly_added():\n    return 'added'\n",
        encoding="utf-8",
    )
    (project / "archive.py").unlink()

    refreshed = incremental_index(project, atlas / "index.json")
    persisted = json.loads((atlas / "index.json").read_text(encoding="utf-8"))

    assert refreshed["incremental"] == {
        "updated": 2,
        "skipped": 1,
        "failed": 0,
        "deleted": 1,
        "changed_files": ["archive.py", "catalog.py", "new_module.py"],
        "failed_files": [],
        "deleted_files": ["archive.py"],
        "changed_file_details": [
            {"path": "archive.py", "status": "deleted"},
            {"path": "catalog.py", "status": "modified"},
            {"path": "new_module.py", "status": "added"},
        ],
    }
    assert {module["path"] for module in persisted["modules"]} == {
        "catalog.py",
        "new_module.py",
        "stable.py",
    }
    names = {symbol["name"] for symbol in persisted["symbols"]}
    assert "obsolete_lookup" not in names
    assert "removed_endpoint" not in names
    assert "fresh_lookup" in names
    assert "newly_added" in names
    assert _symbol(persisted, "existing_lookup")["source"].endswith("return 'after'\n")

    assert search(persisted, "obsolete_lookup", kind="function") == []
    assert search(persisted, "removed_endpoint", kind="function") == []
    assert search(persisted, "fresh_lookup", kind="function")[0]["path"] == "catalog.py"
    assert (
        search(persisted, "newly_added", kind="function")[0]["path"] == "new_module.py"
    )

    assert (
        main(
            [
                "search",
                "newly_added",
                "--atlas",
                str(atlas),
                "--kind",
                "function",
                "--format",
                "json",
            ]
        )
        == 0
    )
    output = json.loads(capsys.readouterr().out)
    assert output["schema"] == "codebase-atlas.symbol-search.v1"
    assert output["data"]["query"] == "newly_added"
    assert output["data"]["kind"] == "function"
    assert len(output["data"]["results"]) == 1
    result = output["data"]["results"][0]
    assert set(result) == {
        "id",
        "name",
        "qualname",
        "kind",
        "type",
        "path",
        "line",
        "source",
        "score",
    }
    assert result["name"] == "newly_added"
    assert result["path"] == "new_module.py"
    assert "def newly_added()" in result["source"]


def test_incremental_refresh_limits_changes_and_deletions_to_selected_directory(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    selected = project / "src"
    selected.mkdir(parents=True)
    (selected / "module.py").write_text(
        "def old_name():\n    return 'before'\n", encoding="utf-8"
    )
    (selected / "deleted.py").write_text(
        "def removed_name():\n    return 'gone'\n", encoding="utf-8"
    )
    (project / "outside.py").write_text(
        "def outside_name():\n    return 'before'\n", encoding="utf-8"
    )
    (project / "outside_deleted.py").write_text(
        "def outside_removed():\n    return 'kept until full refresh'\n",
        encoding="utf-8",
    )
    atlas = tmp_path / "atlas"
    scan(project, atlas)

    (selected / "module.py").write_text(
        "def fresh_name():\n    return 'after'\n", encoding="utf-8"
    )
    (selected / "added.py").write_text(
        "def added_name():\n    return 'added'\n", encoding="utf-8"
    )
    (selected / "deleted.py").unlink()
    (project / "outside.py").write_text(
        "def outside_name():\n    return 'changed outside scope'\n",
        encoding="utf-8",
    )
    (project / "outside_deleted.py").unlink()
    (project / "outside_added.py").write_text(
        "def outside_added():\n    return 'not scanned yet'\n", encoding="utf-8"
    )

    refreshed = incremental_index(project, atlas, paths=["src"])
    summary = refreshed["incremental"]
    assert summary["updated"] == 2
    assert summary["skipped"] == 0
    assert summary["deleted"] == 1
    assert summary["changed_files"] == [
        "src/added.py",
        "src/deleted.py",
        "src/module.py",
    ]
    assert summary["deleted_files"] == ["src/deleted.py"]

    modules = {module["path"]: module for module in refreshed["modules"]}
    assert set(modules) == {
        "outside.py",
        "outside_deleted.py",
        "src/added.py",
        "src/module.py",
    }
    symbols = {symbol["name"] for symbol in refreshed["symbols"]}
    assert "old_name" not in symbols
    assert "removed_name" not in symbols
    assert "fresh_name" in symbols
    assert "added_name" in symbols
    assert "outside_removed" in symbols
    assert "outside_added" not in symbols
    assert "return 'before'" in next(
        symbol["source"]
        for symbol in refreshed["symbols"]
        if symbol["name"] == "outside_name"
    )


def test_incremental_refresh_rejects_paths_outside_project(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "module.py").write_text(
        "def lookup():\n    return 1\n", encoding="utf-8"
    )
    atlas = tmp_path / "atlas"
    scan(project, atlas)

    with pytest.raises(ValueError, match="inside project directory"):
        incremental_index(project, atlas, paths=["../outside.py"])


def test_incremental_refresh_preserves_project_symlink_scope(tmp_path: Path) -> None:
    project = tmp_path / "project"
    source = project / "src"
    source.mkdir(parents=True)
    catalog = source / "catalog.py"
    catalog.write_text(
        "def old_lookup():\n    return 'before'\n", encoding="utf-8"
    )
    (source / "alias.py").symlink_to(catalog.name)
    atlas = tmp_path / "atlas"
    scan(project, atlas)

    catalog.write_text(
        "def fresh_lookup():\n    return 'after'\n", encoding="utf-8"
    )

    refreshed = incremental_index(project, atlas, paths=["src/alias.py"])

    assert refreshed["incremental"]["changed_files"] == ["src/alias.py"]
    assert refreshed["incremental"]["changed_file_details"] == [
        {"path": "src/alias.py", "status": "modified"}
    ]
    assert search(refreshed, "fresh_lookup", kind="function")[0]["path"] == (
        "src/alias.py"
    )
    assert search(refreshed, "old_lookup", kind="function")[0]["path"] == (
        "src/catalog.py"
    )


def test_incremental_refresh_resolves_directory_symlinks_before_parent_segments(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    nested = project / "physical" / "nested"
    nested.mkdir(parents=True)
    module = project / "physical" / "module.py"
    module.write_text(
        "def old_lookup():\n    return 'before'\n", encoding="utf-8"
    )
    (project / "jump").symlink_to(nested, target_is_directory=True)
    atlas = tmp_path / "atlas"
    scan(project, atlas)

    module.write_text(
        "def fresh_lookup():\n    return 'after'\n", encoding="utf-8"
    )

    refreshed = incremental_index(project, atlas, paths=["jump/../module.py"])

    assert refreshed["incremental"]["changed_files"] == ["physical/module.py"]
    assert search(refreshed, "fresh_lookup", kind="function")[0]["path"] == (
        "physical/module.py"
    )
