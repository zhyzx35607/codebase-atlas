from __future__ import annotations

import json
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

from atlas.route_map import scan_routes

REPOSITORY = Path(__file__).resolve().parents[1]
EXAMPLE = REPOSITORY / "examples" / "route_map"
EXPECTED = {
    ("GET", "/health"),
    ("GET", "/api/v1/catalog/products"),
    ("GET", "/api/v1/catalog/products/{product_id}"),
    ("GET", "/api/v1/catalog/products/search"),
    ("POST", "/api/v1/catalog/products/search"),
    ("GET", "/api/v1/management/status"),
    ("GET", "/v1/api/catalog"),
    ("GET", "/v1/api/shop/orders/{order_id}"),
    ("POST", "/v1/api/shop/orders"),
    ("PUT", "/v1/api/shop/orders"),
}


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.targets: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if attributes.get("id"):
            self.ids.add(attributes["id"])
        href = attributes.get("href", "") or ""
        if tag == "a" and href.startswith("#"):
            self.targets.append(href[1:])


def test_example_extracts_nested_prefixes_tags_methods_and_exact_source_lines() -> None:
    report = scan_routes(EXAMPLE)
    assert {
        (method, route["path"])
        for route in report["routes"]
        if route["resolved"]
        for method in route["methods"]
    } == EXPECTED
    assert {
        route["source_path"]
        for route in report["routes"]
        if route["handler_name"] == "health"
    } == {"main.py", "route_demo/main.py"}
    product = next(
        route for route in report["routes"] if route["handler_name"] == "get_product"
    )
    assert set(product["tags"]) == {"公共接口", "版本一", "商品目录", "商品", "详情"}
    for route in report["routes"]:
        definition = report["sources"][route["source_path"]].splitlines()[
            route["lineno"] - 1
        ]
        assert f"def {route['handler_name']}(" in definition
    dynamic = next(
        route for route in report["routes"] if route["handler_name"] == "diagnostics"
    )
    assert not dynamic["resolved"] and dynamic["path"] is None
    assert any("diagnostic_path" in item["expression"] for item in report["pending"])


def test_real_cli_writes_offline_html_with_working_source_anchors(
    tmp_path: Path,
) -> None:
    output = tmp_path / "route-map.html"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "routes",
            str(EXAMPLE),
            "--format",
            "json",
            "--html",
            str(output),
        ],
        cwd=REPOSITORY,
        check=True,
        capture_output=True,
        text=True,
    )
    report = json.loads(result.stdout)
    assert report["pending"]
    document = output.read_text(encoding="utf-8")
    links = _Links()
    links.feed(document)
    assert len(links.targets) >= len(report["routes"])
    assert set(links.targets) <= links.ids
    assert "待确认" in document and "get_product" in document
    assert "公共接口" in document and "/api/v1/catalog/products" in document
    assert 'src="http' not in document and 'href="http' not in document


def test_unresolved_mount_and_unmounted_router_do_not_invent_full_paths(
    tmp_path: Path,
) -> None:
    (tmp_path / "app.py").write_text(
        "from fastapi import FastAPI, APIRouter\n"
        "app = FastAPI()\n"
        "loose = APIRouter(prefix='/loose')\n"
        "@loose.get('/items')\n"
        "def items(): return []\n"
        "app.include_router(make_router(), prefix=read_prefix())\n"
        "raise RuntimeError('扫描不得执行业务源码')\n",
        encoding="utf-8",
    )
    report = scan_routes(tmp_path)
    assert not any(route["resolved"] for route in report["routes"])
    assert any("make_router()" in item["expression"] for item in report["pending"])
    assert all(route["path"] is None for route in report["routes"])
