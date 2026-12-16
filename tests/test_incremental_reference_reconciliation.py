from __future__ import annotations

import json
from pathlib import Path

from codebase_atlas.indexer import incremental_index, scan


def test_incremental_index_clears_reference_to_deleted_symbol(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "provider.py").write_text(
        "def target():\n    return 1\n",
        encoding="utf-8",
    )
    (project / "consumer.py").write_text(
        "from provider import target\n\ndef caller():\n    return target()\n",
        encoding="utf-8",
    )
    atlas = tmp_path / "atlas"
    scan(project, atlas)

    initial = next(
        module
        for module in json.loads((atlas / "index.json").read_text(encoding="utf-8"))[
            "modules"
        ]
        if module["path"] == "consumer.py"
    )
    assert initial["references"][0]["to"] == "provider:target@1"
    assert initial["references"][0]["resolved"] is True
    assert initial["imports"][0]["symbol"] == "provider:target@1"

    (project / "provider.py").unlink()
    refreshed = incremental_index(project, atlas)
    consumer = next(
        module for module in refreshed["modules"] if module["path"] == "consumer.py"
    )

    reference = consumer["references"][0]
    assert reference["target"] == "target"
    assert reference["to"] is None
    assert reference["resolved"] is False
    imported = consumer["imports"][0]
    assert imported["resolved"] is False
    assert imported["target"] is None
    assert "symbol" not in imported


def test_incremental_index_re_resolves_unchanged_symbol_references(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "provider.py").write_text(
        "def target():\n    return 1\n",
        encoding="utf-8",
    )
    (project / "consumer.py").write_text(
        "from provider import target\n\ntarget\n",
        encoding="utf-8",
    )
    atlas = tmp_path / "atlas"
    scan(project, atlas)

    (project / "provider.py").write_text(
        "# moved definition\ndef target():\n    return 1\n",
        encoding="utf-8",
    )
    refreshed = incremental_index(project, atlas, paths=["provider.py"])

    consumer = next(
        module for module in refreshed["modules"] if module["path"] == "consumer.py"
    )
    references = consumer["symbol_references"]
    assert len(references) == 1
    assert references[0]["to"] == "provider:target@2"
    assert references[0]["resolved"] is True


def test_incremental_index_upgrades_legacy_symbol_reference_index(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "provider.py").write_text(
        "def target():\n    return 1\n",
        encoding="utf-8",
    )
    (project / "consumer.py").write_text(
        "from provider import target\n\ntarget\n",
        encoding="utf-8",
    )
    atlas = tmp_path / "atlas"
    scan(project, atlas)

    index_path = atlas / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    index.pop("symbol_references")
    for module in index["modules"]:
        module.pop("symbol_references")
    index_path.write_text(json.dumps(index), encoding="utf-8")

    refreshed = incremental_index(project, atlas, paths=["provider.py"])

    consumer = next(
        module for module in refreshed["modules"] if module["path"] == "consumer.py"
    )
    references = consumer["symbol_references"]
    assert len(references) == 1
    assert references[0]["to"] == "provider:target@1"
    assert references[0]["line"] == 3
    assert refreshed["incremental"]["updated"] == 2
