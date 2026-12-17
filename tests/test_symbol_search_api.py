from __future__ import annotations

from typing import Any

import pytest

from atlas.symbol_search import search


def _index() -> dict[str, Any]:
    source = (
        "NEEDLE header\n"
        "class Catalog:\n"
        "    def lookup(self):\n"
        '        value = "Needle"\n'
        "        return value\n"
        "\n"
        "def standalone():\n"
        '    return "needle"\n'
    )
    symbols = [
        {
            "id": "catalog:Catalog@2",
            "name": "Catalog",
            "qualname": "Catalog",
            "kind": "class",
            "module": "catalog",
            "path": "python/catalog.py",
            "lineno": 2,
            "start_lineno": 2,
            "end_lineno": 5,
            "source": 'class Catalog:\n    def lookup(self):\n        value = "Needle"\n        return value\n',
        },
        {
            "id": "catalog:Catalog.lookup@3",
            "name": "lookup",
            "qualname": "Catalog.lookup",
            "kind": "function",
            "module": "catalog",
            "path": "python/catalog.py",
            "lineno": 3,
            "start_lineno": 3,
            "end_lineno": 5,
            "source": '    def lookup(self):\n        value = "Needle"\n        return value\n',
        },
        {
            "id": "catalog:standalone@7",
            "name": "standalone",
            "qualname": "standalone",
            "kind": "function",
            "module": "catalog",
            "path": "python/catalog.py",
            "lineno": 7,
            "start_lineno": 7,
            "end_lineno": 8,
            "source": 'def standalone():\n    return "needle"\n',
        },
    ]
    return {
        "modules": [
            {
                "id": "catalog",
                "name": "catalog",
                "path": "python/catalog.py",
                "language": "python",
                "source": source,
                "symbols": symbols,
            },
            {
                "id": "rust_lib",
                "name": "rust_lib",
                "path": "rust/src/lib.rs",
                "language": "rust",
                "source": 'pub fn find() { let marker = "needle"; }\n',
                "symbols": [],
            },
        ],
        "symbols": symbols,
    }


def test_default_symbol_search_retains_legacy_result_fields() -> None:
    results = search(_index(), "lookup")

    assert len(results) == 1
    assert set(results[0]) == {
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
    assert results[0]["qualname"] == "Catalog.lookup"


def test_text_search_reports_original_lines_and_innermost_symbols() -> None:
    results = search(
        _index(), "needle", mode="text", path="python/catalog.py", limit=10
    )

    by_line = {result["line"]: result for result in results}
    assert set(by_line) == {1, 4, 8}
    assert by_line[1]["kind"] == "file"
    assert by_line[1]["symbol"] is None
    assert by_line[4]["kind"] == "method"
    assert by_line[4]["symbol"] == "Catalog.lookup"
    assert by_line[8]["kind"] == "function"
    assert by_line[8]["symbol"] == "standalone"
    assert all(result["language"] == "python" for result in results)
    assert by_line[4]["source_line"] == 2
    assert 'value = "Needle"' in by_line[4]["snippet"]


def test_text_search_applies_path_and_language_filters_before_limit() -> None:
    results = search(
        _index(),
        "needle",
        mode="text",
        path="rust/**/*.rs",
        language="rs",
        limit=1,
    )

    assert len(results) == 1
    assert results[0]["path"] == "rust/src/lib.rs"
    assert results[0]["language"] == "rust"


def test_context_is_clamped_to_available_file_boundaries() -> None:
    results = search(_index(), "NEEDLE", mode="text", context=20)

    header = next(result for result in results if result["line"] == 1)
    assert header["source_line"] == 1
    assert header["snippet"].splitlines()[0] == "NEEDLE header"
    assert len(header["snippet"].splitlines()) == 8


def test_legacy_index_text_search_uses_only_indexed_symbol_snippets() -> None:
    legacy_index = {
        "modules": [
            {
                "id": "legacy",
                "name": "legacy",
                "path": "legacy.py",
                "source": "",
                "symbols": [],
            }
        ],
        "symbols": [
            {
                "id": "legacy:run@10",
                "name": "run",
                "qualname": "run",
                "kind": "function",
                "module": "legacy",
                "path": "legacy.py",
                "lineno": 10,
                "source": 'def run():\n    return "indexed needle"\n',
            }
        ],
    }

    results = search(legacy_index, "indexed needle", mode="text")

    assert len(results) == 1
    assert results[0]["line"] == 11
    assert results[0]["symbol"] == "run"
    assert "indexed needle" in results[0]["snippet"]


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"mode": "unknown"}, "搜索模式"),
        ({"context": -1}, "上下文行数"),
        ({"context": True}, "上下文行数"),
        ({"limit": True}, "结果数量"),
        ({"path": "  "}, "路径筛选"),
        ({"language": "javascript"}, "语言筛选"),
    ],
)
def test_search_rejects_invalid_options(options: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        search(_index(), "needle", **options)
