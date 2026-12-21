from __future__ import annotations

from pathlib import Path

from atlas.callers import analyze


def test_star_import_does_not_fall_back_to_same_module_symbol(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "provider.py").write_text(
        "def target():\n    return 'provider'\n", encoding="utf-8"
    )
    (project / "caller.py").write_text(
        "def target():\n    return 'local'\n"
        "\nfrom provider import *\n"
        "\ndef caller():\n    return target()\n",
        encoding="utf-8",
    )

    report = analyze(project, symbol="caller.target")

    assert not report["callers"]


def test_same_module_calls_still_resolve_without_star_import(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "plain.py").write_text(
        "def target():\n    return 'local'\n\ndef caller():\n    return target()\n",
        encoding="utf-8",
    )

    report = analyze(project, symbol="plain.target")

    assert [edge["caller"]["qualname"] for edge in report["callers"]] == ["caller"]
