from __future__ import annotations

import json
from pathlib import Path

import pytest

from codebase_atlas.cli import main
from codebase_atlas.indexer import scan


def _query_atlas(tmp_path: Path) -> Path:
    project = tmp_path / "project"
    package = project / "sample_app"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "alpha.py").write_text(
        "def lookup(value):\n    return value + 1\n",
        encoding="utf-8",
    )
    (package / "beta.py").write_text(
        "def lookup(value):\n    return value - 1\n",
        encoding="utf-8",
    )
    (package / "consumer.py").write_text(
        "from sample_app.alpha import lookup as alpha_lookup\n"
        "from sample_app.beta import lookup as beta_lookup\n"
        "\n"
        "def run(value):\n"
        "    return alpha_lookup(value) + beta_lookup(value)\n",
        encoding="utf-8",
    )
    atlas = tmp_path / "atlas"
    scan(project, atlas)
    return atlas


def test_symbol_query_json_keeps_same_name_definitions_distinct_and_adds_calls(
    tmp_path: Path, capsys
) -> None:
    atlas = _query_atlas(tmp_path)

    assert (
        main(
            [
                "symbol-query",
                "lookup",
                "--atlas",
                str(atlas),
                "--kind",
                "function",
                "--calls",
                "--format",
                "json",
            ]
        )
        == 0
    )

    output = json.loads(capsys.readouterr().out)
    assert output["schema"] == "codebase-atlas.symbol-query.v1"
    report = output["data"]
    assert report["query"] == "lookup"
    assert report["kind"] == "function"
    assert report["with_calls"] is True
    assert report["call_scope"] == "static_resolved_direct_calls_only"
    assert report["match_count"] == 2
    assert len(report["results"]) == 2

    results = {result["path"]: result for result in report["results"]}
    assert set(results) == {"sample_app/alpha.py", "sample_app/beta.py"}
    assert results["sample_app/alpha.py"]["line"] == 1
    assert results["sample_app/beta.py"]["line"] == 1
    assert results["sample_app/alpha.py"]["id"] != results["sample_app/beta.py"]["id"]

    alpha_call = results["sample_app/alpha.py"]["calls"]
    beta_call = results["sample_app/beta.py"]["calls"]
    assert len(alpha_call) == len(beta_call) == 1
    assert alpha_call[0]["path"] == beta_call[0]["path"] == "sample_app/consumer.py"
    assert alpha_call[0]["line"] == 5
    assert beta_call[0]["line"] == 5
    assert alpha_call[0]["source"] == "alpha_lookup(value)"
    assert beta_call[0]["source"] == "beta_lookup(value)"
    assert alpha_call[0]["caller"]["qualname"] == "run"
    assert beta_call[0]["caller"]["qualname"] == "run"


def test_symbol_query_text_shows_definitions_and_resolved_call_locations(
    tmp_path: Path, capsys
) -> None:
    atlas = _query_atlas(tmp_path)

    assert (
        main(
            [
                "symbol-query",
                "lookup",
                "--atlas",
                str(atlas),
                "--calls",
            ]
        )
        == 0
    )

    output = capsys.readouterr().out
    assert "sample_app.alpha.lookup" in output
    assert "sample_app.beta.lookup" in output
    assert "sample_app/alpha.py:1" in output
    assert "sample_app/beta.py:1" in output
    assert "sample_app/consumer.py:5" in output
    assert "匹配数量：2" in output
    assert "alpha_lookup(value)" in output
    assert "beta_lookup(value)" in output
    assert "仅已静态解析的直接调用" in output


def test_symbol_query_reports_python_and_rust_languages(tmp_path: Path, capsys) -> None:
    project = tmp_path / "polyglot"
    project.mkdir()
    rust_source = project / "src" / "lib.rs"
    rust_source.parent.mkdir()
    rust_source.write_text(
        "pub fn calculate_total(items: &[u32]) -> u32 {\n    items.iter().sum()\n}\n",
        encoding="utf-8",
    )
    (project / "pricing.py").write_text(
        "def calculate_total(items: list[int]) -> int:\n    return sum(items)\n",
        encoding="utf-8",
    )
    atlas = tmp_path / "atlas"
    scan(project, atlas)

    assert (
        main(
            [
                "symbol-query",
                "calculate_total",
                "--atlas",
                str(atlas),
                "--kind",
                "function",
                "--exact",
                "--format",
                "json",
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)["data"]
    results = {result["path"]: result for result in report["results"]}
    assert set(results) == {"pricing.py", "src/lib.rs"}
    assert results["pricing.py"]["line"] == 1
    assert results["pricing.py"]["language"] == "python"
    assert results["src/lib.rs"]["line"] == 1
    assert results["src/lib.rs"]["language"] == "rust"

    assert (
        main(
            [
                "symbol-query",
                "calculate_total",
                "--atlas",
                str(atlas),
                "--kind",
                "function",
                "--exact",
            ]
        )
        == 0
    )
    text = capsys.readouterr().out
    assert "pricing.py:1  [语言：Python]" in text
    assert "src/lib.rs:1  [语言：Rust]" in text


def test_symbol_query_exact_matches_identity_and_filters_path(
    tmp_path: Path, capsys
) -> None:
    atlas = _query_atlas(tmp_path)

    assert (
        main(
            [
                "symbol-query",
                "sample_app.alpha.lookup",
                "--atlas",
                str(atlas),
                "--kind",
                "function",
                "--exact",
                "--path",
                "sample_app/alpha.py",
                "--format",
                "json",
            ]
        )
        == 0
    )
    output = json.loads(capsys.readouterr().out)
    report = output["data"]
    assert report["exact"] is True
    assert report["path"] == "sample_app/alpha.py"
    assert len(report["results"]) == 1
    result = report["results"][0]
    assert result["path"] == "sample_app/alpha.py"
    assert result["qualname"] == "lookup"

    assert (
        main(
            [
                "symbol-query",
                result["id"],
                "--atlas",
                str(atlas),
                "--kind",
                "function",
                "--exact",
                "--format",
                "json",
            ]
        )
        == 0
    )
    id_report = json.loads(capsys.readouterr().out)["data"]
    assert [item["id"] for item in id_report["results"]] == [result["id"]]


def test_symbol_query_exact_does_not_match_name_fragments(
    tmp_path: Path, capsys
) -> None:
    atlas = _query_atlas(tmp_path)

    assert main(["symbol-query", "look", "--atlas", str(atlas), "--exact"]) == 0

    output = capsys.readouterr().out
    assert "没有找到" in output
    assert "look" in output


@pytest.mark.parametrize("query", ["Lookup", "models.Lookup"])
def test_symbol_query_exact_matches_class_without_similarly_named_classes(
    tmp_path: Path, capsys, query: str
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "models.py").write_text(
        "class Lookup:\n    pass\n\nclass LookupCache:\n    pass\n",
        encoding="utf-8",
    )
    atlas = tmp_path / "atlas"
    scan(project, atlas)

    assert (
        main(
            [
                "symbol-query",
                query,
                "--atlas",
                str(atlas),
                "--kind",
                "class",
                "--exact",
                "--format",
                "json",
            ]
        )
        == 0
    )

    report = json.loads(capsys.readouterr().out)["data"]
    assert report["match_count"] == 1
    result = report["results"][0]
    assert result["qualname"] == "Lookup"
    assert result["kind"] == "class"
    assert result["path"] == "models.py"
    assert result["line"] == 1


@pytest.mark.parametrize(
    "path_filter",
    [
        "alpha.py",
        "sample_app/alpha.py",
        "sample_app/**/alpha.py",
        r".\sample_app\alpha.py",
    ],
)
def test_symbol_query_path_filters_definitions_but_keeps_external_callers(
    tmp_path: Path, capsys, path_filter: str
) -> None:
    atlas = _query_atlas(tmp_path)

    assert (
        main(
            [
                "symbol-query",
                "lookup",
                "--atlas",
                str(atlas),
                "--exact",
                "--path",
                path_filter,
                "--limit",
                "1",
                "--calls",
                "--format",
                "json",
            ]
        )
        == 0
    )

    report = json.loads(capsys.readouterr().out)["data"]
    assert report["match_count"] == 1
    assert len(report["results"]) == 1
    result = report["results"][0]
    assert result["path"] == "sample_app/alpha.py"
    assert len(result["calls"]) == 1
    assert result["calls"][0]["path"] == "sample_app/consumer.py"
    assert result["calls"][0]["caller"]["qualname"] == "run"


def test_symbol_query_calls_exclude_unresolved_heuristic_and_other_references(
    tmp_path: Path, capsys
) -> None:
    atlas = _query_atlas(tmp_path)
    index_path = atlas / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    symbol_id = next(
        symbol["id"]
        for symbol in index["symbols"]
        if symbol["path"] == "sample_app/alpha.py"
    )
    reference = next(
        item
        for item in index["references"]
        if item["kind"] == "call" and item.get("to") == symbol_id
    )
    index["references"].append(dict(reference))
    for position, override in enumerate(
        [
            {"resolved": False},
            {"confidence": "heuristic"},
            {"kind": "import"},
            {"to": "unrelated:lookup@1"},
        ],
        start=1,
    ):
        index["references"].append(
            {
                **reference,
                "line": 50 + position,
                "call_source": f"ignored_reference_{position}()",
                **override,
            }
        )
    index_path.write_text(json.dumps(index), encoding="utf-8")

    assert (
        main(
            [
                "symbol-query",
                symbol_id,
                "--atlas",
                str(atlas),
                "--exact",
                "--calls",
                "--format",
                "json",
            ]
        )
        == 0
    )

    report = json.loads(capsys.readouterr().out)["data"]
    assert report["match_count"] == 1
    calls = report["results"][0]["calls"]
    assert len(calls) == 1
    assert calls[0]["line"] == 5
    assert calls[0]["source"] == "alpha_lookup(value)"


def test_symbol_query_match_count_includes_results_hidden_by_limit(
    tmp_path: Path, capsys
) -> None:
    atlas = _query_atlas(tmp_path)

    assert (
        main(
            [
                "symbol-query",
                "lookup",
                "--atlas",
                str(atlas),
                "--kind",
                "function",
                "--limit",
                "1",
                "--format",
                "json",
            ]
        )
        == 0
    )

    report = json.loads(capsys.readouterr().out)["data"]
    assert report["match_count"] == 2
    assert len(report["results"]) == 1


def test_symbol_query_no_match_is_successful_in_text_and_json(
    tmp_path: Path, capsys
) -> None:
    atlas = _query_atlas(tmp_path)
    query = "missing_symbol"

    assert main(["symbol-query", query, "--atlas", str(atlas)]) == 0
    text = capsys.readouterr().out
    assert "没有找到" in text
    assert query in text

    assert (
        main(
            [
                "symbol-query",
                query,
                "--atlas",
                str(atlas),
                "--format",
                "json",
            ]
        )
        == 0
    )
    output = json.loads(capsys.readouterr().out)
    assert output["schema"] == "codebase-atlas.symbol-query.v1"
    assert output["data"]["query"] == query
    assert output["data"]["with_calls"] is False
    assert output["data"]["call_scope"] is None
    assert output["data"]["match_count"] == 0
    assert output["data"]["results"] == []


def test_symbol_query_reads_legacy_module_references_and_source(
    tmp_path: Path, capsys
) -> None:
    atlas = tmp_path / "legacy-index.json"
    atlas.write_text(
        json.dumps(
            {
                "modules": [
                    {
                        "name": "sample_app.legacy",
                        "path": "sample_app/legacy.py",
                        "symbols": [
                            {
                                "id": "function:sample_app.legacy.lookup:1",
                                "name": "lookup",
                                "qualname": "lookup",
                                "kind": "function",
                                "lineno": 1,
                                "source": "def lookup(value):\n    return value\n",
                            },
                            {
                                "id": "function:sample_app.legacy.run:4",
                                "name": "run",
                                "qualname": "run",
                                "kind": "function",
                                "lineno": 4,
                            },
                        ],
                        "references": [
                            {
                                "from": "function:sample_app.legacy.run:4",
                                "to": "function:sample_app.legacy.lookup:1",
                                "kind": "call",
                                "resolved": True,
                                "confidence": "static",
                                "path": "sample_app/legacy.py",
                                "line": 5,
                                "source": "lookup(value)",
                            }
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    assert (
        main(
            [
                "symbol-query",
                "lookup",
                "--atlas",
                str(atlas),
                "--calls",
                "--format",
                "json",
            ]
        )
        == 0
    )

    output = json.loads(capsys.readouterr().out)
    result = output["data"]["results"][0]
    assert result["path"] == "sample_app/legacy.py"
    assert result["calls"] == [
        {
            "path": "sample_app/legacy.py",
            "line": 5,
            "source": "lookup(value)",
            "caller": {
                "name": "run",
                "qualname": "run",
                "path": "sample_app/legacy.py",
                "line": 4,
            },
            "confidence": "static",
        }
    ]

    assert (
        main(
            [
                "symbol-query",
                "sample_app.legacy.lookup",
                "--atlas",
                str(atlas),
                "--exact",
                "--path",
                "sample_app/legacy.py",
                "--calls",
                "--format",
                "json",
            ]
        )
        == 0
    )
    exact_report = json.loads(capsys.readouterr().out)["data"]
    assert exact_report["match_count"] == 1
    assert exact_report["results"] == [result]
