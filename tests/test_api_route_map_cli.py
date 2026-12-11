from __future__ import annotations

import json
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
EXAMPLE = REPOSITORY / "examples" / "route_map" / "route_demo"


class _Page(HTMLParser):
    def __init__(self, document: str) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.targets: list[str] = []
        self.rows: list[dict[str, str | None]] = []
        self.external_assets: list[str] = []
        self.feed(document)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if attributes.get("id"):
            self.ids.add(attributes["id"])
        href = attributes.get("href") or ""
        if tag == "a" and href.startswith("#"):
            self.targets.append(href[1:])
        if "data-route-row" in attributes:
            self.rows.append(attributes)
        asset = attributes.get("src") or (href if tag == "link" else "")
        if asset.startswith(("http:", "https:", "//")):
            self.external_assets.append(asset)


def _cli(*arguments: str) -> str:
    return subprocess.run(
        [sys.executable, "-m", "atlas", *arguments],
        cwd=REPOSITORY,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def test_api_route_map_cli_links_example_routes_to_indexed_source(
    tmp_path: Path,
) -> None:
    index_directory = tmp_path / "index"
    _cli("scan", str(EXAMPLE), "--out", str(index_directory))
    index = json.loads((index_directory / "index.json").read_text(encoding="utf-8"))
    symbols = {symbol["id"]: symbol for symbol in index["symbols"]}
    output = tmp_path / "offline" / "routes.html"
    report = json.loads(
        _cli("api-route-map", str(EXAMPLE), "--format", "json", "--html", str(output))
    )

    assert {
        (method, route["path"])
        for route in report["routes"]
        if route["resolved"]
        for method in route["methods"]
    } == {
        ("GET", "/health"),
        ("GET", "/v1/api/catalog"),
        ("GET", "/v1/api/shop/orders/{order_id}"),
        ("POST", "/v1/api/shop/orders"),
        ("PUT", "/v1/api/shop/orders"),
    }
    assert report["pending"]
    for route in report["routes"]:
        symbol = symbols[route["handler_id"]]
        assert (symbol["path"], symbol["lineno"], symbol["name"]) == (
            route["source_path"],
            route["lineno"],
            route["handler_name"],
        )
        source = (EXAMPLE / route["source_path"]).read_text(encoding="utf-8")
        assert (
            f"def {route['handler_name']}(" in source.splitlines()[route["lineno"] - 1]
        )

    document = output.read_text(encoding="utf-8")
    page = _Page(document)
    assert len(page.rows) == len(report["routes"])
    assert page.targets and set(page.targets) <= page.ids
    assert {"route-search", "method-filter"} <= page.ids
    assert any("/v1/api/shop/orders" in row.get("data-search", "") for row in page.rows)
    assert any("POST" in row.get("data-methods", "") for row in page.rows)
    assert not page.external_assets

    filtered = json.loads(
        _cli(
            "api-route-map",
            str(EXAMPLE),
            "--format",
            "json",
            "--path",
            "/SHOP/ORDERS",
            "--method",
            "get",
        )
    )
    assert [
        (route["path"], route["methods"], route["handler_name"])
        for route in filtered["routes"]
    ] == [("/v1/api/shop/orders/{order_id}", ["GET"], "read_order")]


def test_api_route_map_cli_preserves_flask_sources_and_scan_exclusions(
    tmp_path: Path,
) -> None:
    project = tmp_path / "flask_app"
    project.mkdir()
    source = (
        "from flask import Blueprint, Flask\n"
        "app = Flask(__name__)\n"
        "catalog = Blueprint('catalog', __name__, url_prefix='/api')\n"
        "@catalog.route('/items', methods=['GET', 'POST'])\n"
        "def items(): return []\n"
        "app.register_blueprint(catalog, url_prefix='/v1')\n"
        "raise RuntimeError('扫描不得执行业务源码')\n"
    )
    (project / "app.py").write_text(source, encoding="utf-8")
    for directory in (".tmp", ".venv"):
        excluded = project / directory
        excluded.mkdir()
        (excluded / "ignored.py").write_text(source, encoding="utf-8")
    output = tmp_path / "flask.html"
    report = json.loads(
        _cli("api-route-map", str(project), "--format", "json", "--html", str(output))
    )
    assert len(report["routes"]) == 1
    route = report["routes"][0]
    assert (route["framework"], route["path"], route["methods"]) == (
        "flask",
        "/v1/items",
        ["GET", "POST"],
    )
    assert (route["source_path"], route["lineno"], route["handler_name"]) == (
        "app.py",
        5,
        "items",
    )
    document = output.read_text(encoding="utf-8")
    page = _Page(document)
    assert page.targets and set(page.targets) <= page.ids
    assert "def items(): return []" in document
    filtered = json.loads(
        _cli(
            "api-route-map",
            str(project),
            "--format",
            "json",
            "--path",
            "/v1",
            "--method",
            "post",
        )
    )
    assert filtered["routes"] == report["routes"]
    empty = json.loads(
        _cli("api-route-map", str(project), "--format", "json", "--method", "DELETE")
    )
    assert empty["routes"] == []


def test_api_route_map_marks_dynamic_flask_methods_for_review(tmp_path: Path) -> None:
    project = tmp_path / "flask_app"
    project.mkdir()
    (project / "app.py").write_text(
        "from flask import Flask\n"
        "app = Flask(__name__)\n"
        "METHODS = configured_methods()\n"
        "@app.route('/dynamic', methods=METHODS)\n"
        "def dynamic(): return []\n",
        encoding="utf-8",
    )
    output = tmp_path / "flask.html"
    report = json.loads(
        _cli("api-route-map", str(project), "--format", "json", "--html", str(output))
    )

    route = report["routes"][0]
    assert route["methods"] == []
    assert route["methods_dynamic"]
    assert any(
        item["kind"] == "动态方法" and item["expression"] == "METHODS"
        for item in report["pending"]
    )
    page = _Page(output.read_text(encoding="utf-8"))
    assert page.rows[0]["data-methods"] == ""
    assert "未知方法" in output.read_text(encoding="utf-8")
    assert "HTTP 方法列表不是字面量" in output.read_text(encoding="utf-8")
