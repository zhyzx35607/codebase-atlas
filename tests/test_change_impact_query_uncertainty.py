from __future__ import annotations

from pathlib import Path
from typing import Any

import codebase_atlas.indexer
from atlas.change_impact_query import analyze, render_markdown, render_text


def _symbol(
    identifier: str, name: str, module: str, path: str, line: int
) -> dict[str, Any]:
    return {
        "id": identifier,
        "name": name,
        "qualname": name,
        "module": module,
        "path": path,
        "lineno": line,
    }


def _install_index(monkeypatch: Any, data: dict[str, Any]) -> list[Path]:
    read_paths: list[Path] = []

    def read_index(path: str | Path) -> tuple[None, None, dict[str, Any]]:
        read_paths.append(Path(path))
        return None, None, data

    monkeypatch.setattr("atlas.change_impact_query._read_atlas_index", read_index)
    monkeypatch.setattr(
        codebase_atlas.indexer,
        "scan",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("unexpected scan")
        ),
    )
    return read_paths


def test_reports_uncertain_incoming_and_outgoing_calls_without_name_guessing(
    tmp_path: Path, monkeypatch: Any
) -> None:
    target = _symbol("app.core.target", "target", "app.core", "app/core.py", 1)
    caller = _symbol("app.client.caller", "caller", "app.client", "app/client.py", 4)
    other = _symbol("app.core.other", "other", "app.core", "app/core.py", 8)
    references = [
        {
            "from": caller["id"],
            "to": target["id"],
            "kind": "call",
            "path": "app/client.py",
            "line": 10,
            "call_source": "target()",
            "resolved": True,
            "confidence": "static",
        },
        {
            "from": caller["id"],
            "to": target["id"],
            "kind": "call",
            "path": "app/client.py",
            "line": 11,
            "call_source": "target()",
            "resolved": False,
            "confidence": "heuristic",
        },
        {
            "from": caller["id"],
            "to": target["id"],
            "kind": "call",
            "path": "app/client.py",
            "line": 12,
            "call_source": "target()",
            "resolved": True,
            "confidence": "dynamic",
        },
        {
            "from": target["id"],
            "to": None,
            "target": "external()",
            "kind": "call",
            "path": "app/core.py",
            "line": 3,
            "call_source": "external()",
            "resolved": False,
            "confidence": "unresolved",
        },
        {
            "from": None,
            "to": None,
            "target": "dynamic_call()",
            "kind": "call",
            "path": "app/core.py",
            "line": 5,
            "call_source": "dynamic_call()",
            "resolved": False,
            "confidence": "heuristic",
        },
        {
            "from": caller["id"],
            "to": None,
            "target": "target",
            "kind": "call",
            "path": "app/client.py",
            "line": 13,
            "call_source": "target()",
            "resolved": False,
            "confidence": "unresolved",
        },
        {
            "from": other["id"],
            "to": None,
            "target": "external()",
            "kind": "call",
            "path": "app/core.py",
            "line": 9,
            "call_source": "external()",
            "resolved": False,
            "confidence": "unresolved",
        },
        {
            "from": caller["id"],
            "to": target["id"],
            "kind": "inheritance",
            "path": "app/client.py",
            "line": 14,
            "resolved": False,
            "confidence": "unresolved",
        },
    ]
    data = {
        "modules": [
            {"id": "app.core", "path": "app/core.py"},
            {"id": "app.client", "path": "app/client.py"},
        ],
        "symbols": [target, caller, other],
        "references": references,
        "symbol_references": [
            {
                "from": caller["id"],
                "to": target["id"],
                "kind": "reference",
                "path": "app/client.py",
                "line": 15,
                "resolved": False,
                "confidence": "unresolved",
            }
        ],
    }
    read_paths = _install_index(monkeypatch, data)

    report = analyze(tmp_path, symbol_query="app.core.target")

    assert len(read_paths) == 1
    assert report["callers"] == [
        {
            "caller": "app.client.caller",
            "caller_module": "app.client",
            "caller_path": "app/client.py",
            "caller_line": 4,
            "path": "app/client.py",
            "line": 10,
            "source": "target()",
            "target": "app.core.target",
        }
    ]
    uncertain = report["uncertain_references"]
    assert [(item["direction"], item["line"]) for item in uncertain] == [
        ("incoming", 11),
        ("incoming", 12),
        ("outgoing", 3),
        ("outgoing", 5),
    ]
    assert [item["confidence"] for item in uncertain] == [
        "heuristic",
        "dynamic",
        "unresolved",
        "heuristic",
    ]
    assert all(item["kind"] == "call" for item in uncertain)
    assert not any(item["line"] in {9, 13, 14, 15} for item in uncertain)
    assert "不确定调用（4）" in render_text(report)
    assert "潜在调用方：app.client.caller → app.core.target" in render_text(report)
    assert "## 不确定调用（4）" in render_markdown(report)
    assert "置信度：`dynamic`" in render_markdown(report)


def test_reads_legacy_nested_references_and_deduplicates_flattened_copy(
    tmp_path: Path, monkeypatch: Any
) -> None:
    target = _symbol("app.core.target", "target", "app.core", "app/core.py", 1)
    reference = {
        "from": None,
        "to": None,
        "target": "external()",
        "kind": "call",
        "path": "app/core.py",
        "line": 2,
        "call_source": "external()",
        "resolved": False,
        "confidence": "unresolved",
    }
    data = {
        "modules": [
            {
                "id": "app.core",
                "path": "app/core.py",
                "symbols": [target],
                "references": [reference],
            }
        ],
        "symbols": [target],
        "references": [dict(reference)],
    }
    _install_index(monkeypatch, data)

    report = analyze(tmp_path, file_query="app/core.py")

    assert len(report["uncertain_references"]) == 1
    assert report["uncertain_references"][0]["direction"] == "outgoing"
    assert report["uncertain_references"][0]["caller"] == "app.core.<module>"


def test_legacy_nested_only_references_are_reported(
    tmp_path: Path, monkeypatch: Any
) -> None:
    target = _symbol("app.core.target", "target", "app.core", "app/core.py", 1)
    caller = _symbol("app.client.caller", "caller", "app.client", "app/client.py", 4)
    data = {
        "modules": [
            {"id": "app.core", "path": "app/core.py", "symbols": [target]},
            {
                "id": "app.client",
                "path": "app/client.py",
                "symbols": [caller],
                "references": [
                    {
                        "from": caller["id"],
                        "to": target["id"],
                        "kind": "call",
                        "path": "app/client.py",
                        "line": 7,
                        "call_source": "target()",
                        "resolved": False,
                        "confidence": "unresolved",
                    }
                ],
            },
        ],
        "symbols": [target, caller],
    }
    _install_index(monkeypatch, data)

    report = analyze(tmp_path, symbol_query="app.core.target")

    assert len(report["uncertain_references"]) == 1
    assert report["uncertain_references"][0]["direction"] == "incoming"
    assert report["uncertain_references"][0]["caller"] == "app.client.caller"
