"""将静态 HTTP 路由关联到仓库索引中的处理函数和源码。"""

from __future__ import annotations

import tokenize
from pathlib import Path
from typing import Any

from atlas.route_map.extract import scan_routes as scan_fastapi_routes
from codebase_atlas.indexer import index_project


def scan_routes(
    project: str | Path, *, index: dict[str, Any] | None = None
) -> dict[str, Any]:
    """复用代码索引提取 FastAPI、Flask 路由，不执行业务源码。"""
    root = Path(project).expanduser().resolve()
    if index is None:
        index = index_project(root)
    source_paths = {
        module["path"] for module in index["modules"] if module["path"].endswith(".py")
    }
    report = scan_fastapi_routes(root, source_paths=source_paths)
    symbols = {
        (symbol["path"], symbol["lineno"], symbol["name"]): symbol
        for symbol in index["symbols"]
        if symbol["kind"] != "class"
    }
    for route in report["routes"]:
        symbol = symbols[(route["source_path"], route["lineno"], route["handler_name"])]
        route["handler_id"] = symbol["id"]
        route["module"] = symbol["module"]

    for indexed_route in index["routes"]:
        if indexed_route["framework"] != "flask":
            continue
        route = {
            **indexed_route,
            "handler_id": indexed_route["handler"],
            "group": indexed_route["module"],
            "tags": [],
        }
        report["routes"].append(route)
        if not route["resolved"]:
            report["pending"].append(
                {
                    "kind": "动态路径或前缀",
                    "reason": "路由路径或挂载前缀无法静态确认，请对照源码检查。",
                    "expression": route["path_expression"] or "",
                    "source_path": route["source_path"],
                    "lineno": route["lineno"],
                    "handler_name": route["handler_name"],
                }
            )
        if route.get("methods_dynamic"):
            report["pending"].append(
                {
                    "kind": "动态方法",
                    "reason": "HTTP 方法列表不是字面量，无法静态确认。",
                    "expression": route.get("methods_expression") or "",
                    "source_path": route["source_path"],
                    "lineno": route["lineno"],
                    "handler_name": route["handler_name"],
                }
            )

    referenced_paths = {
        item["source_path"] for item in [*report["routes"], *report["pending"]]
    }
    for source_path in sorted(referenced_paths - report["sources"].keys()):
        try:
            with tokenize.open(root / source_path) as stream:
                report["sources"][source_path] = stream.read()
        except (OSError, UnicodeError):
            continue
    report["sources"] = dict(sorted(report["sources"].items()))
    report["routes"].sort(
        key=lambda item: (
            item["source_path"],
            item["lineno"],
            item["methods"],
            item["path"] or item["path_expression"] or "",
        )
    )
    report["pending"].sort(
        key=lambda item: (
            item["source_path"],
            item["lineno"],
            item["kind"],
            item["expression"],
        )
    )
    return report
