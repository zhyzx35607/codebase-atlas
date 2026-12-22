"""Build module dependency graphs from Python and Rust repositories."""

from __future__ import annotations

import difflib
import posixpath
from pathlib import Path
from typing import Any

from codebase_atlas.architecture.graph import build_graph, filter_graph
from codebase_atlas.indexer import index_project


def analyze(root: str | Path) -> dict[str, Any]:
    """Index a repository and return its graph and source parse failures."""
    index = index_project(root)
    graph = build_graph(index)
    graph["parse_errors"] = [
        {"path": module.get("path", ""), "error": module["error"]}
        for module in index.get("modules", [])
        if module.get("error")
    ]
    return graph


def direct_dependencies(graph: dict[str, Any], module: str) -> dict[str, Any]:
    """Return one module and its resolved direct dependencies.

    The selector may be an indexed module ID or an exact project-relative path.
    IDs take precedence because language-specific module IDs need not resemble
    their source paths.
    """
    nodes = {node["id"]: node for node in graph.get("nodes", [])}
    selected = nodes.get(module)
    if selected is None:
        normalized_selector = _normalize_module_path(module)
        path_matches = [
            node
            for node in nodes.values()
            if _normalize_module_path(str(node.get("path", ""))) == normalized_selector
        ]
        if len(path_matches) == 1:
            selected = path_matches[0]
        elif len(path_matches) > 1:
            matches = ", ".join(sorted(node["id"] for node in path_matches))
            raise ValueError(f"模块路径匹配到多个模块：{module}（{matches}）。")

    if selected is None:
        suggestions = _module_suggestions(nodes, module)
        if suggestions:
            available = "；".join(
                f"{node['id']}（{node.get('path', '路径未知')}）"
                for node in suggestions
            )
            hint = f"候选 module id：{available}。"
        else:
            hint = "当前项目没有已索引模块。"
        raise ValueError(
            f"未找到模块：{module}。请使用精确 module id 或项目相对路径。{hint}"
        )

    dependencies = []
    for edge in graph.get("edges", []):
        if edge["source"] == selected["id"] and edge["target"] in nodes:
            dependencies.append({"module": nodes[edge["target"]], "edge": edge})
    dependencies.sort(key=lambda item: item["module"]["id"])
    return {"module": selected, "dependencies": dependencies}


def _normalize_module_path(path: str) -> str:
    return posixpath.normpath(path.replace("\\", "/")).removeprefix("./")


def _module_suggestions(
    nodes: dict[str, dict[str, Any]], selector: str, limit: int = 5
) -> list[dict[str, Any]]:
    module_ids = sorted(nodes)
    paths = {
        _normalize_module_path(str(node.get("path", ""))): node
        for node in nodes.values()
    }
    choices = [*module_ids, *paths]
    close_matches = difflib.get_close_matches(selector, choices, n=limit, cutoff=0.25)
    suggestions = []
    seen = set()
    for match in close_matches:
        node = nodes.get(match) or paths.get(match)
        if node is not None and node["id"] not in seen:
            suggestions.append(node)
            seen.add(node["id"])
    if not suggestions:
        suggestions = [nodes[module_id] for module_id in module_ids[:limit]]
    return suggestions


__all__ = [
    "analyze",
    "build_graph",
    "direct_dependencies",
    "filter_graph",
]
