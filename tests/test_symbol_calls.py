from __future__ import annotations

import json
from pathlib import Path

import pytest

from atlas.symbol_calls import analyze, render_html
from codebase_atlas.cli import main
from codebase_atlas.indexer import scan


def _project(root: Path) -> Path:
    package = root / "sample_app"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "core.py").write_text(
        "def target(value):\n    return value\n\n"
        "def twice(value):\n    return target(value) + target(value + 1)\n\n"
        "def recursive(value):\n"
        "    return recursive(value - 1) if value else target(value)\n\n"
        "def invoke(callback, value):\n    return callback(value)\n",
        encoding="utf-8",
    )
    (package / "api.py").write_text(
        "from sample_app.core import target as imported_target\n\n"
        "def entry(value):\n    return imported_target(value)\n",
        encoding="utf-8",
    )
    return root


def test_symbol_calls_report_static_aliases_recursive_edges_and_unresolved_calls(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path / "project")
    report = analyze(project, symbol="sample_app.core.target", depth=2)

    assert any(edge["caller"]["qualname"] == "entry" for edge in report["callers"])
    recursive = next(
        edge for edge in report["callers"] if edge["caller"]["name"] == "recursive"
    )
    assert recursive["line"] == 8
    assert recursive["source"] == "target(value)"
    assert all(edge["depth"] <= 2 for edge in report["callers"])
    same_line_calls = [
        edge for edge in report["callers"] if edge["caller"]["name"] == "twice"
    ]
    assert [edge["source"] for edge in same_line_calls] == [
        "target(value)",
        "target(value + 1)",
    ]

    dynamic = analyze(project, symbol="sample_app.core.invoke")
    assert not dynamic["callees"]
    assert dynamic["unresolved"][0]["target"] == "callback"
    assert dynamic["unresolved"][0]["line"] == 11

    document = render_html(report, project)
    assert '<details class="edge">' in document
    assert "target(value)" in document
    assert "在项目中打开源码" in document


def test_symbol_calls_requires_unambiguous_name_and_accepts_file_location(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path / "project")
    other = project / "sample_app" / "other.py"
    other.write_text("def target(value):\n    return -value\n", encoding="utf-8")
    with pytest.raises(ValueError, match="有歧义"):
        analyze(project, symbol="target")

    report = analyze(project, file="sample_app/core.py", line=1)
    assert report["symbol"]["id"] == "sample_app.core:target@1"


def test_symbol_calls_loads_existing_atlas_index(tmp_path: Path, monkeypatch) -> None:
    project = _project(tmp_path / "project")
    atlas_directory = tmp_path / "atlas"
    scan(project, atlas_directory)

    def fail_if_rescanned(_: str | Path) -> dict:
        pytest.fail("an existing Atlas index should be reused")

    monkeypatch.setattr("atlas.symbol_calls.index_project", fail_if_rescanned)
    report = analyze(
        project,
        index_path=atlas_directory,
        symbol="sample_app.core.target",
    )
    index_file_report = analyze(
        project,
        index_path=atlas_directory / "index.json",
        symbol="sample_app.core.target",
    )

    assert report["symbol"]["id"] == "sample_app.core:target@1"
    assert index_file_report["symbol"] == report["symbol"]


def test_symbol_calls_uses_source_root_override_for_absolute_file_queries(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path / "indexed-project")
    atlas_directory = tmp_path / "atlas"
    scan(project, atlas_directory)
    source_root = tmp_path / "source-checkout"
    source_project = _project(source_root)

    report = analyze(
        tmp_path / "other-project",
        index_path=atlas_directory,
        root_path=source_project,
        file=str(source_project / "sample_app" / "core.py"),
        line=1,
    )

    assert report["symbol"]["id"] == "sample_app.core:target@1"


@pytest.mark.parametrize("index_file", [False, True])
def test_symbol_calls_cli_reuses_atlas_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    index_file: bool,
) -> None:
    project = _project(tmp_path / "project")
    atlas_directory = tmp_path / "atlas"
    scan(project, atlas_directory)

    def fail_if_rescanned(_: str | Path) -> dict:
        pytest.fail("an existing Atlas index should be reused")

    monkeypatch.setattr("atlas.symbol_calls.index_project", fail_if_rescanned)
    atlas = atlas_directory / "index.json" if index_file else atlas_directory
    status = main(
        [
            "symbol-calls",
            str(project),
            "--symbol",
            "sample_app.core.target",
            "--atlas",
            str(atlas),
            "--format",
            "json",
        ]
    )

    assert status == 0
    report = json.loads(capsys.readouterr().out)
    assert report["symbol"]["id"] == "sample_app.core:target@1"


def test_symbol_calls_cli_help_describes_atlas_option(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as result:
        main(["symbol-calls", "--help"])

    assert result.value.code == 0
    output = capsys.readouterr().out
    assert "用法：" in output
    assert "--atlas" in output
    assert "index.json" in output
