from __future__ import annotations

import json
from html.parser import HTMLParser
from pathlib import Path

import pytest

from atlas.symbol_search.render import render_html, render_json


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.identifiers: set[str] = set()
        self.hrefs: list[str] = []
        self.external_assets: list[str] = []

    def handle_starttag(
        self, tag: str, attributes: list[tuple[str, str | None]]
    ) -> None:
        values = dict(attributes)
        identifier = values.get("id")
        if identifier:
            assert identifier not in self.identifiers
            self.identifiers.add(identifier)
        href = values.get("href")
        if href:
            self.hrefs.append(href)
        if tag in {"script", "img", "link"}:
            self.external_assets.append(values.get("src") or values.get("href") or "")


def _report() -> dict[str, object]:
    return {
        "query": "lookup_商品",
        "kind": "function",
        "results": [
            {
                "id": "catalog.lookup_商品",
                "name": "lookup_商品",
                "qualname": "lookup_商品",
                "kind": "function",
                "type": "函数",
                "path": "商品/catalog file.py",
                "line": 40,
                "source": "def lookup_商品():\n    return '<script>alert(1)</script>'",
                "score": 0,
            }
        ],
    }


def test_json_keeps_versioned_shape_location_source_and_optional_metadata() -> None:
    report = _report()
    report["results"][0]["module"] = "catalog"
    report["results"][0]["snippet"] = "匹配片段"

    rendered = render_json(report)
    assert rendered.endswith("\n")
    assert "lookup_商品" in rendered
    assert json.loads(rendered) == {
        "schema": "codebase-atlas.symbol-search.v1",
        "data": report,
    }
    assert report["results"][0]["line"] == 40


def test_html_has_working_offline_line_links_and_local_source_uri(
    tmp_path: Path,
) -> None:
    report = _report()
    rendered = render_html(report, source_root=tmp_path)
    page = _PageParser()
    page.feed(rendered)

    assert '<html lang="zh-CN">' in rendered
    assert "商品/catalog file.py:40" in rendered
    assert "lookup_商品" in rendered
    assert "函数" in rendered
    assert "40</a>" in rendered
    assert "41</a>" in rendered
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered
    assert "<script>alert(1)</script>" not in rendered
    assert "#result-1-L40" in page.hrefs
    assert "#result-1-L41" in page.hrefs
    assert all(
        href[1:] in page.identifiers for href in page.hrefs if href.startswith("#")
    )
    expected_source = (tmp_path / "商品/catalog file.py").as_uri() + "#L40"
    assert expected_source in page.hrefs
    assert page.external_assets == []


def test_html_does_not_truncate_context_and_duplicate_symbols_get_unique_anchors() -> (
    None
):
    report = _report()
    report["results"][0]["source"] = "\n".join(
        f"value_{number} = {number}" for number in range(15)
    )
    report["results"].append(dict(report["results"][0]))
    rendered = render_html(report)
    page = _PageParser()
    page.feed(rendered)

    assert "result-1-L40" in page.identifiers
    assert "result-2-L40" in page.identifiers
    assert "result-1-L54" in page.identifiers
    assert "result-1-L55" not in page.identifiers
    assert "value_14" in rendered
    assert "源码片段已截断" not in rendered


def test_html_context_excerpt_contains_the_symbol_at_its_original_line() -> None:
    report = _report()
    report["results"][0].update(
        {
            "source_line": 20,
            "source": "\n".join(f"source line {number}" for number in range(20, 61)),
        }
    )
    rendered = render_html(report)
    page = _PageParser()
    page.feed(rendered)

    assert "result-1-L40" in page.identifiers
    assert "#result-1-L40" in page.hrefs
    assert "40</a><code>source line 40</code>" in rendered
    assert "result-1-L20" in page.identifiers
    assert "result-1-L60" in page.identifiers
    assert "result-1-L61" not in page.identifiers


@pytest.mark.parametrize("context", [0, 3, 20])
def test_html_uses_complete_context_excerpt_instead_of_symbol_source(
    context: int,
) -> None:
    report = _report()
    report["context"] = context
    report["results"][0].update(
        {
            "source": "def lookup_商品():\n    return 'symbol source'",
            "context": "\n".join(
                f"context line {number}" for number in range(40 - context, 41 + context)
            ),
            "context_start_line": 40 - context,
            "context_end_line": 40 + context,
        }
    )
    rendered = render_html(report)
    page = _PageParser()
    page.feed(rendered)

    source_anchors = {
        identifier
        for identifier in page.identifiers
        if identifier.startswith("result-1-L")
    }
    assert source_anchors == {
        f"result-1-L{number}" for number in range(40 - context, 41 + context)
    }
    assert "40</a><code>context line 40</code>" in rendered
    assert 'class="source-line matched" id="result-1-L40"' in rendered
    assert "symbol source" not in rendered
    assert f"上下文：前后各 {context} 行" in rendered


def test_html_shows_language_and_related_symbols_with_working_embedded_links() -> None:
    report = _report()
    report.update({"mode": "text", "path": "src/*.rs", "language": "rust"})
    report["results"][0].update(
        {
            "language": "rust",
            "context_start_line": 39,
            "context": "pub struct Catalog;\nfn lookup_商品() {}",
            "related_symbols": [
                {"name": "Catalog", "kind": "class", "line": 39},
                {
                    "name": "Catalog.find",
                    "kind": "method",
                    "path": "related.rs",
                    "line": 62,
                },
            ],
        }
    )
    report["results"].append(
        {
            "name": "find",
            "qualname": "Catalog.find",
            "kind": "method",
            "path": "related.rs",
            "line": 62,
            "source": "fn find() {}",
        }
    )
    rendered = render_html(report)
    page = _PageParser()
    page.feed(rendered)

    assert "模式：text" in rendered
    assert "路径筛选：src/*.rs" in rendered
    assert "语言：rust" in rendered
    assert "<dt>语言</dt><dd>rust</dd>" in rendered
    assert "相关符号" in rendered
    assert "Catalog.find" in rendered
    assert "#result-1-L39" in page.hrefs
    assert "#result-2-L62" in page.hrefs
    assert all(
        href[1:] in page.identifiers for href in page.hrefs if href.startswith("#")
    )


def test_html_escapes_related_symbols_and_filter_metadata() -> None:
    report = _report()
    payload = '<svg onload="alert(1)">'
    report.update({"mode": payload, "path": payload, "language": payload})
    report["results"][0].update(
        {
            "language": payload,
            "related_symbols": [
                {"name": payload, "kind": payload, "path": payload, "line": 40}
            ],
        }
    )
    rendered = render_html(report)
    page = _PageParser()
    page.feed(rendered)

    assert payload not in rendered
    assert html_escape(payload) in rendered
    assert page.external_assets == []


def html_escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def test_html_escapes_all_untrusted_text_and_blocks_source_path_escape(
    tmp_path: Path,
) -> None:
    report = _report()
    report["query"] = '<img src=x onerror="alert(1)">'
    report["kind"] = '<svg onload="alert(2)">'
    report["results"][0].update(
        {
            "id": '<script>alert("id")</script>',
            "qualname": '"><img src=x onerror=alert(3)>',
            "path": "../outside.py",
            "type": "<iframe src=x>",
        }
    )
    rendered = render_html(report, source_root=tmp_path)
    page = _PageParser()
    page.feed(rendered)

    assert '<img src=x onerror="alert(1)">' not in rendered
    assert '<svg onload="alert(2)">' not in rendered
    assert "<iframe src=x>" not in rendered
    assert not any(href.startswith("file:") for href in page.hrefs)
    assert page.external_assets == []


def test_html_missing_source_and_empty_results_remain_navigable() -> None:
    report = _report()
    report["results"][0]["source"] = ""
    rendered = render_html(report)
    page = _PageParser()
    page.feed(rendered)

    assert "索引未包含可显示的源码片段" in rendered
    assert "#result-1" in page.hrefs
    assert "result-1" in page.identifiers
    assert "没有找到与“none”匹配的符号或文件。" in render_html(
        {"query": "none", "kind": None, "results": []}
    )
