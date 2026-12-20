"""Find a shortest static dependency path between two project modules."""

from __future__ import annotations

import io
import tokenize
from collections import deque
from pathlib import Path
from typing import Any

from atlas.module_graph import direct_dependencies
from codebase_atlas.architecture.graph import build_graph
from codebase_atlas.indexer import index_project


def analyze(root: str | Path, source: str, target: str) -> dict[str, Any]:
    """Return a shortest dependency route between two indexed modules.

    ``source`` and ``target`` may be module IDs or exact project-relative source
    paths.  Dependency graph edges point from the module that imports or calls
    another module to that module, so the route follows the same direction.
    Unknown selectors are reported by :func:`atlas.module_graph.direct_dependencies`.
    """
    project = Path(root).expanduser().resolve()
    index = index_project(project)
    graph = build_graph(index)
    python_nodes = {
        node["id"]: node
        for node in graph.get("nodes", [])
        if node.get("language") == "python"
    }
    selector_graph = {**graph, "nodes": list(python_nodes.values()), "edges": []}

    source_node = direct_dependencies(selector_graph, source)["module"]
    target_node = direct_dependencies(selector_graph, target)["module"]
    source_id = source_node["id"]
    target_id = target_node["id"]

    if source_id == target_id:
        return {
            "source": source_node,
            "target": target_node,
            "path": [source_id],
            "edges": [],
            "diagnostics": [],
        }

    modules = {
        module["id"]: module
        for module in index.get("modules", [])
        if module.get("language", "python") == "python"
    }
    symbols = {
        symbol["id"]: symbol
        for module in modules.values()
        for symbol in module.get("symbols", [])
    }
    symbols.update(
        {
            symbol["id"]: symbol
            for symbol in index.get("symbols", [])
            if symbol.get("language", "python") == "python"
        }
    )
    source_lines: dict[str, list[str]] = {}
    adjacency: dict[str, list[dict[str, Any]]] = {
        module_id: [] for module_id in python_nodes
    }
    edges_by_pair: dict[tuple[str, str], dict[str, Any]] = {}

    def add_import_edge(module_id: str, imported: dict[str, Any]) -> None:
        target_id = imported.get("target")
        if (
            not imported.get("resolved")
            or module_id == target_id
            or target_id not in python_nodes
        ):
            return
        module = modules[module_id]
        line = imported.get("line")
        edge = {
            "source": module_id,
            "target": target_id,
            "path": module.get("path"),
            "line": line if isinstance(line, int) else None,
            "statement": (
                _source_line(project, module, line, source_lines)
                if isinstance(line, int)
                else ""
            ),
        }
        _keep_first_edge(edge, edges_by_pair)

    for module_id, module in modules.items():
        for imported in module.get("imports", []):
            add_import_edge(module_id, imported)

    for edge in edges_by_pair.values():
        adjacency[edge["source"]].append(edge)
    for neighbors in adjacency.values():
        neighbors.sort(key=_edge_order)

    predecessor: dict[str, str | None] = {source_id: None}
    queue: deque[str] = deque([source_id])
    while queue and target_id not in predecessor:
        current = queue.popleft()
        for edge in adjacency.get(current, []):
            neighbor = edge["target"]
            if neighbor in predecessor:
                continue
            predecessor[neighbor] = current
            queue.append(neighbor)
            if neighbor == target_id:
                break

    if target_id not in predecessor:
        return {
            "source": source_node,
            "target": target_node,
            "path": [],
            "edges": [],
            "diagnostics": [
                (
                    f"无路径：未找到从 {source_id} 到 {target_id} 的静态导入依赖路径。"
                    "当前分析仅覆盖可静态解析到项目内 Python 模块的导入。"
                )
            ],
        }

    path: list[str] = []
    current: str | None = target_id
    while current is not None:
        path.append(current)
        current = predecessor[current]
    path.reverse()
    route_edges = [
        edges_by_pair[(path[index], path[index + 1])] for index in range(len(path) - 1)
    ]
    return {
        "source": source_node,
        "target": target_node,
        "path": path,
        "edges": route_edges,
        "diagnostics": [],
    }


def _edge_order(edge: dict[str, Any]) -> tuple[str, str, int, str]:
    line = edge["line"] if isinstance(edge["line"], int) else 0
    return edge["target"], edge["path"] or "", line, edge["statement"]


def _keep_first_edge(
    edge: dict[str, Any], edges_by_pair: dict[tuple[str, str], dict[str, Any]]
) -> None:
    pair = (edge["source"], edge["target"])
    current = edges_by_pair.get(pair)
    if current is None or _edge_order(edge) < _edge_order(current):
        edges_by_pair[pair] = edge


def _source_line(
    project: Path,
    module: dict[str, Any],
    line: int,
    source_lines: dict[str, list[str]],
) -> str:
    path = module["path"]
    if path not in source_lines:
        source = module.get("source")
        if source:
            source_lines[path] = source.splitlines()
        else:
            try:
                contents = (project / path).read_bytes()
                encoding, _ = tokenize.detect_encoding(io.BytesIO(contents).readline)
                source_lines[path] = contents.decode(encoding).splitlines()
            except (OSError, SyntaxError, UnicodeError):
                source_lines[path] = []
    lines = source_lines[path]
    if 1 <= line <= len(lines):
        return lines[line - 1].strip()
    return ""


__all__ = ["analyze"]
