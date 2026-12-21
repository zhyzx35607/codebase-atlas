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
        _keep_edge_reference(edge, edges_by_pair)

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
                    f"无路径：当前已分析范围内未找到从 {source_id} 到 {target_id} "
                    "的静态导入依赖路径。分析范围仅覆盖可静态解析到项目内 Python 模块的导入。"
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


def _reference_order(reference: dict[str, Any]) -> tuple[str, int, str]:
    line = reference["line"] if isinstance(reference["line"], int) else 0
    return reference["path"] or "", line, reference["statement"]


def _edge_order(edge: dict[str, Any]) -> tuple[str, str, int, str]:
    reference = edge["references"][0]
    line = reference["line"] if isinstance(reference["line"], int) else 0
    return edge["target"], reference["path"] or "", line, reference["statement"]


def _keep_edge_reference(
    edge: dict[str, Any], edges_by_pair: dict[tuple[str, str], dict[str, Any]]
) -> None:
    pair = (edge["source"], edge["target"])
    current = edges_by_pair.get(pair)
    reference = {
        "path": edge["path"],
        "line": edge["line"],
        "statement": edge["statement"],
    }
    if current is None:
        edge["references"] = [reference]
        edges_by_pair[pair] = edge
        return

    references = current["references"]
    if reference not in references:
        references.append(reference)
        references.sort(key=_reference_order)
    first_reference = references[0]
    current.update(first_reference)


def _reference_label(reference: dict[str, Any], *, markdown: bool = False) -> str:
    path = reference.get("path")
    line = reference.get("line")
    if path and isinstance(line, int):
        location = f"{path}:{line}"
        if markdown:
            location = f"`{location}`"
    elif path:
        location = f"{path}，行号不可用"
    else:
        location = "源码位置信息不可用"
    statement = reference.get("statement")
    return f"{location}，{statement}" if statement else location


def _relationship(path: list[str], edges: list[dict[str, Any]]) -> str:
    if not path:
        return "无路径"
    if not edges:
        return "同一模块"
    if len(edges) == 1:
        return "直接依赖"
    return "间接依赖"


def render_text(report: dict[str, Any]) -> str:
    """Render a dependency route with every known import location."""
    path = report["path"]
    edges = report["edges"]
    hops: int | str = len(edges) if path else "无路径"
    lines = [
        f"模块依赖路径：{report['source']['id']} → {report['target']['id']}",
        f"关系类型：{_relationship(path, edges)}",
        f"总跳数：{hops}",
        f"源模块：{report['source']['id']}（{report['source'].get('path') or '源码路径不可用'}）",
        f"目标模块：{report['target']['id']}（{report['target'].get('path') or '源码路径不可用'}）",
        f"路径：{' → '.join(path) if path else '（无）'}",
    ]
    if edges:
        lines.append("依赖边：")
        for edge in edges:
            references = edge.get("references", [])
            if not references:
                references = [
                    {
                        "path": edge.get("path"),
                        "line": edge.get("line"),
                        "statement": edge.get("statement", ""),
                    }
                ]
            evidence = "；".join(
                _reference_label(item) for item in references
            )
            lines.append(f"  {edge['source']} → {edge['target']}（{evidence}）")
    lines.extend(report.get("diagnostics", []))
    return "\n".join(lines) + "\n"


def render_markdown(report: dict[str, Any]) -> str:
    """Render the terminal route details as a Markdown reading list."""
    path = report["path"]
    edges = report["edges"]
    hops: int | str = len(edges) if path else "无路径"
    lines = [
        "# 模块依赖路径阅读清单",
        "",
        f"- 关系类型：{_relationship(path, edges)}",
        f"- 总跳数：{hops}",
        f"- 源模块：`{report['source']['id']}`（`{report['source'].get('path') or '源码路径不可用'}`）",
        f"- 目标模块：`{report['target']['id']}`（`{report['target'].get('path') or '源码路径不可用'}`）",
        f"- 路径：{' → '.join(f'`{module}`' for module in path) if path else '（无）'}",
        "",
        "## 逐跳阅读位置",
        "",
    ]
    if edges:
        for edge in edges:
            references = edge.get("references", [])
            if not references:
                references = [
                    {
                        "path": edge.get("path"),
                        "line": edge.get("line"),
                        "statement": edge.get("statement", ""),
                    }
                ]
            evidence = "；".join(
                _reference_label(item, markdown=True) for item in references
            )
            lines.append(f"- `{edge['source']}` → `{edge['target']}`：{evidence}")
    else:
        lines.append("无路径。" if not path else "同一模块，无需跨模块跳转。")
    if report.get("diagnostics"):
        lines.extend(["", "## 说明", "", *report["diagnostics"]])
    return "\n".join(lines).rstrip() + "\n"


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


__all__ = ["analyze", "render_markdown", "render_text"]
