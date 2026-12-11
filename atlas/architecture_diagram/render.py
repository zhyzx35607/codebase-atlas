"""Render indexed module relationships as a directory-level Mermaid graph."""

from __future__ import annotations

from collections import defaultdict
from pathlib import PureWindowsPath
from typing import Any


def _directory(node: dict[str, Any], depth: int) -> str:
    path = str(node.get("path", "")).replace("\\", "/")
    directory = path.rpartition("/")[0]
    parts = [part for part in directory.split("/") if part and part != "."]
    return "/".join(parts[:depth]) or "."


def _label(value: str) -> str:
    escaped = {
        "#": "#35;",
        '"': "#quot;",
        "|": "#124;",
        "\n": " ",
        "\r": " ",
    }
    return "".join(escaped.get(character, character) for character in value)


def _cycle_info(
    edges: list[dict[str, Any]],
) -> tuple[set[str], set[tuple[str, str]]]:
    adjacency: dict[str, list[str]] = defaultdict(list)
    reverse_adjacency: dict[str, list[str]] = defaultdict(list)
    nodes: set[str] = set()
    for edge in edges:
        source = edge["source"]
        target = edge["target"]
        nodes.update((source, target))
        adjacency[source].append(target)
        reverse_adjacency[target].append(source)

    visited: set[str] = set()
    finished: list[str] = []
    for node in sorted(nodes):
        if node in visited:
            continue
        visited.add(node)
        stack = [(node, iter(adjacency[node]))]
        while stack:
            current, neighbors = stack[-1]
            target = next(neighbors, None)
            if target is None:
                finished.append(current)
                stack.pop()
            elif target not in visited:
                visited.add(target)
                stack.append((target, iter(adjacency[target])))

    component_by_node: dict[str, int] = {}
    components: list[list[str]] = []
    for node in reversed(finished):
        if node in component_by_node:
            continue
        component_id = len(components)
        component = []
        stack = [node]
        component_by_node[node] = component_id
        while stack:
            current = stack.pop()
            component.append(current)
            for source in reverse_adjacency[current]:
                if source not in component_by_node:
                    component_by_node[source] = component_id
                    stack.append(source)
        components.append(component)

    cyclic_components = {
        index
        for index, component in enumerate(components)
        if len(component) > 1 or any(node in adjacency[node] for node in component)
    }
    cyclic_nodes = {
        node
        for node, component_id in component_by_node.items()
        if component_id in cyclic_components
    }
    cyclic_edges = {
        (edge["source"], edge["target"])
        for edge in edges
        if component_by_node[edge["source"]] == component_by_node[edge["target"]]
        and component_by_node[edge["source"]] in cyclic_components
    }
    return cyclic_nodes, cyclic_edges


def render_mermaid(
    graph: dict[str, Any], directory_depth: int = 1, directory: str = "."
) -> str:
    """Render an indexed module graph, merging modules at a directory depth.

    ``directory_depth`` starts at one for the first directory below the project
    root. A larger value keeps more path segments visible. Files in the project
    root are grouped under ``项目根目录``. ``directory`` filters modules to a
    project-relative directory and its descendants before grouping.
    """
    if directory_depth < 1:
        raise ValueError("directory_depth 必须大于或等于 1")

    directory = directory.replace("\\", "/")
    if directory.startswith("/") or PureWindowsPath(directory).drive:
        raise ValueError("目录必须是项目根目录下的相对路径")
    directory_parts = [part for part in directory.split("/") if part and part != "."]
    if ".." in directory_parts:
        raise ValueError("目录不能包含 ..")
    directory = "/".join(directory_parts) or "."

    nodes = graph.get("nodes", [])
    if directory != ".":
        filtered_nodes = []
        for node in nodes:
            path = str(node.get("path", "")).replace("\\", "/")
            node_directory = "/".join(
                part
                for part in path.rpartition("/")[0].split("/")
                if part and part != "."
            )
            if node_directory == directory or node_directory.startswith(
                f"{directory}/"
            ):
                filtered_nodes.append(node)
        nodes = filtered_nodes
        if not nodes:
            raise ValueError(f"指定目录没有匹配到已索引模块：{directory}")

    node_ids = {node["id"] for node in nodes}
    edges = [
        edge
        for edge in graph.get("edges", [])
        if edge["source"] in node_ids and edge["target"] in node_ids
    ]
    module_directories = {
        node["id"]: _directory(node, directory_depth) for node in nodes
    }

    member_counts: dict[str, int] = defaultdict(int)
    for directory in module_directories.values():
        member_counts[directory] += 1

    directory_ids = {
        directory: f"directory_{index}"
        for index, directory in enumerate(sorted(member_counts))
    }
    cyclic_modules, cyclic_module_edges = _cycle_info(edges)
    cyclic_directories = {
        module_directories[module]
        for module in cyclic_modules
        if module in module_directories
    }

    grouped_edges: dict[tuple[str, str], dict[str, Any]] = {}
    for edge in edges:
        source = module_directories.get(edge["source"])
        target = module_directories.get(edge["target"])
        if source is None or target is None:
            continue
        cyclic = (edge["source"], edge["target"]) in cyclic_module_edges
        if source == target and not cyclic:
            continue
        key = (source, target)
        grouped = grouped_edges.setdefault(key, {"count": 0, "cyclic": False})
        grouped["count"] += edge.get("count", 1)
        grouped["cyclic"] = grouped["cyclic"] or cyclic

    directory_graph_edges = [
        {"source": source, "target": target}
        for source, target in grouped_edges
        if source != target
    ]
    cyclic_aggregate_directories, cyclic_aggregate_edges = _cycle_info(
        directory_graph_edges
    )
    cyclic_directories.update(cyclic_aggregate_directories)

    lines = [
        "flowchart LR",
        "  %% 红色节点和连线表示循环依赖。",
        "  classDef cyclic fill:#fff1f0,stroke:#b42318,stroke-width:2px;",
    ]
    for directory in sorted(member_counts):
        label = "项目根目录" if directory == "." else directory
        label += f"（{member_counts[directory]} 个模块）"
        lines.append(f'  {directory_ids[directory]}["{_label(label)}"]')

    cyclic_edge_indexes = []
    for index, ((source, target), relationship) in enumerate(
        sorted(grouped_edges.items())
    ):
        count = relationship["count"]
        label = f"{count} 项引用"
        if relationship["cyclic"] or (source, target) in cyclic_aggregate_edges:
            label = f"循环依赖，{label}"
            cyclic_edge_indexes.append(index)
        lines.append(
            f"  {directory_ids[source]} -->|{_label(label)}| {directory_ids[target]}"
        )

    cyclic_ids = [directory_ids[directory] for directory in sorted(cyclic_directories)]
    if cyclic_ids:
        lines.append(f"  class {','.join(cyclic_ids)} cyclic;")
    for index in cyclic_edge_indexes:
        lines.append(f"  linkStyle {index} stroke:#b42318,stroke-width:2px;")

    return "\n".join(lines) + "\n"


__all__ = ["render_mermaid"]
