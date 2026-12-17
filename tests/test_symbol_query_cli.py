from __future__ import annotations

import json
from pathlib import Path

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
    assert "alpha_lookup(value)" in output
    assert "beta_lookup(value)" in output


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
                                "module": "sample_app.legacy",
                                "path": "sample_app/legacy.py",
                                "lineno": 1,
                                "source": "def lookup(value):\n    return value\n",
                            },
                            {
                                "id": "function:sample_app.legacy.run:4",
                                "name": "run",
                                "qualname": "run",
                                "kind": "function",
                                "module": "sample_app.legacy",
                                "path": "sample_app/legacy.py",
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
