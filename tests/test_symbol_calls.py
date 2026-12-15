from __future__ import annotations

import json
from pathlib import Path

import pytest

from atlas.symbol_calls import analyze, analyze_path, render_html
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


def _path_project(root: Path) -> Path:
    app = root / "app"
    targets = app / "targets"
    targets.mkdir(parents=True)
    (app / "__init__.py").write_text("", encoding="utf-8")
    (targets / "__init__.py").write_text("", encoding="utf-8")
    (targets / "alpha.py").write_text(
        "def process(value):\n    return value + 1\n", encoding="utf-8"
    )
    (targets / "beta.py").write_text(
        "def process(value):\n    return value - 1\n", encoding="utf-8"
    )
    (app / "flows.py").write_text(
        "from app.targets.alpha import process as alpha_process\n"
        "from app.targets.beta import process as beta_process\n"
        "\n"
        "def leaf(value):\n    return value\n"
        "\n"
        "def left(value):\n    return leaf(value)\n"
        "\n"
        "def right(value):\n    return leaf(value + 1)\n"
        "\n"
        "def start(value):\n    return left(value) + right(value)\n"
        "\n"
        "def recursive(value):\n"
        "    if value:\n        return recursive(value - 1)\n"
        "    return leaf(value)\n"
        "\n"
        "def call_alpha(value):\n    return alpha_process(value)\n"
        "\n"
        "def call_beta(value):\n    return beta_process(value)\n",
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

    normalized = analyze(project, file="sample_app/unused/../core.py", line=1)
    assert normalized["symbol"]["id"] == "sample_app.core:target@1"


def test_symbol_calls_prefers_exact_case_before_casefold_fallback(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "case_names.py").write_text(
        "def Foo():\n    return 'upper'\n\ndef foo():\n    return 'lower'\n",
        encoding="utf-8",
    )

    upper = analyze(project, symbol="Foo")
    lower = analyze(project, symbol="foo")
    assert upper["symbol"]["qualname"] == "Foo"
    assert lower["symbol"]["qualname"] == "foo"
    with pytest.raises(ValueError, match="有歧义"):
        analyze(project, symbol="FOO")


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


def test_symbol_call_paths_enumerate_branches_and_bound_recursive_routes(
    tmp_path: Path,
) -> None:
    project = _path_project(tmp_path / "project")

    branched = analyze_path(
        project,
        from_symbol="app.flows.start",
        to_symbol="app.flows.leaf",
        max_depth=3,
    )

    assert branched["found"] is True
    paths = branched["paths"]
    assert {tuple(node["qualname"] for node in path["nodes"]) for path in paths} == {
        ("start", "left", "leaf"),
        ("start", "right", "leaf"),
    }
    assert all(path["depth"] == 2 for path in paths)
    assert all(len(path["edges"]) == path["depth"] for path in paths)
    assert all(
        edge["source"]
        in {"left(value)", "right(value)", "leaf(value)", "leaf(value + 1)"}
        for path in paths
        for edge in path["edges"]
    )

    limited = analyze_path(
        project,
        from_symbol="app.flows.start",
        to_symbol="app.flows.leaf",
        max_depth=3,
        max_paths=1,
    )
    assert limited["found"] is True
    assert len(limited["paths"]) == 1
    assert "受 --max-paths 限制" in limited["message"]

    recursive = analyze_path(
        project,
        from_symbol="app.flows.recursive",
        to_symbol="app.flows.leaf",
        max_depth=4,
    )
    assert recursive["found"] is True
    assert recursive["paths"]
    assert all(path["depth"] <= 4 for path in recursive["paths"])
    assert all(
        len({node["id"] for node in path["nodes"]}) == len(path["nodes"])
        for path in recursive["paths"]
    )


def test_symbol_call_paths_disambiguate_same_name_targets_and_report_no_path(
    tmp_path: Path,
) -> None:
    project = _path_project(tmp_path / "project")

    alpha = analyze_path(
        project,
        from_symbol="app.flows.call_alpha",
        to_symbol="app.targets.alpha.process",
    )
    assert alpha["found"] is True
    assert len(alpha["paths"]) == 1
    assert alpha["paths"][0]["nodes"][-1]["module"] == "app.targets.alpha"
    assert alpha["paths"][0]["edges"][0]["source"] == "alpha_process(value)"

    missing = analyze_path(
        project,
        from_symbol="app.flows.call_alpha",
        to_symbol="app.targets.beta.process",
    )
    assert missing["found"] is False
    assert missing["paths"] == []
    assert missing["message"]


def test_symbol_call_path_excludes_dynamic_dispatch_and_reports_unresolved_call(
    tmp_path: Path,
) -> None:
    project = _path_project(tmp_path / "project")
    (project / "app" / "flows.py").write_text(
        (project / "app" / "flows.py").read_text(encoding="utf-8")
        + "\n"
        + "def invoke(callback, value):\n"
        + "    return callback(value)\n\n"
        + "def dynamic_call(value):\n"
        + "    return invoke(alpha_process, value)\n",
        encoding="utf-8",
    )

    report = analyze_path(
        project,
        from_symbol="app.flows.dynamic_call",
        to_symbol="app.targets.alpha.process",
    )

    assert report["found"] is False
    assert report["paths"] == []
    assert [
        (item["caller"]["qualname"], item["target"]) for item in report["unresolved"]
    ] == [("invoke", "callback")]
    assert "未确认调用" in report["message"]


def test_symbol_call_path_cli_renders_json_and_text(tmp_path: Path, capsys) -> None:
    project = _path_project(tmp_path / "project")
    arguments = [
        "symbol-call-path",
        str(project),
        "--from-symbol",
        "app.flows.start",
        "--to-symbol",
        "app.flows.leaf",
        "--max-depth",
        "3",
    ]

    assert main([*arguments, "--format", "json"]) == 0
    json_output = capsys.readouterr().out
    report = json.loads(json_output)
    assert report["found"] is True
    assert len(report["paths"]) == 2

    assert main([*arguments, "--format", "text"]) == 0
    text_output = capsys.readouterr().out
    assert "start" in text_output
    assert "leaf" in text_output
    assert "left(value)" in text_output
    assert "right(value)" in text_output
