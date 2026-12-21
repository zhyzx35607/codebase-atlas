"""Build a portable module graph using Atlas's established static resolutions."""

from __future__ import annotations

from collections import defaultdict
from typing import Any


def cycle_info(
    edges: list[dict[str, Any]],
) -> tuple[set[str], set[tuple[str, str]]]:
    """Return nodes and edges that participate in directed dependency cycles."""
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


def _clusters(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    packages: dict[str, list[str]] = defaultdict(list)
    for node in nodes:
        packages[node["package"]].append(node["id"])
    return [
        {"id": package, "name": package, "nodes": sorted(members)}
        for package, members in sorted(packages.items())
    ]


def filter_graph(
    graph: dict[str, Any],
    packages: list[str] | None = None,
    *,
    directories: list[str] | None = None,
    languages: list[str] | None = None,
) -> dict[str, Any]:
    """Keep selected packages, directories, and languages with visible edges only."""
    nodes = [
        {**node}
        for node in graph["nodes"]
        if (
            not packages
            or any(
                node["package"] == package or node["package"].startswith(package + ".")
                for package in packages
            )
        )
        and (
            not directories
            or any(
                node["directory"] == directory
                or node["directory"].startswith(directory.rstrip("/") + "/")
                for directory in directories
            )
        )
        and (not languages or node["language"] in languages)
    ]
    visible = {node["id"] for node in nodes}
    edges = [
        edge
        for edge in graph["edges"]
        if edge["source"] in visible and edge["target"] in visible
    ]
    incoming_counts: dict[str, int] = defaultdict(int)
    outgoing_counts: dict[str, int] = defaultdict(int)
    for edge in edges:
        outgoing_counts[edge["source"]] += 1
        incoming_counts[edge["target"]] += 1
    for node in nodes:
        incoming = incoming_counts[node["id"]]
        outgoing = outgoing_counts[node["id"]]
        node["incoming_count"] = incoming
        node["outgoing_count"] = outgoing
        node["relationship_count"] = incoming + outgoing
    return {
        **graph,
        "nodes": nodes,
        "edges": edges,
        "clusters": _clusters(nodes),
    }


def build_graph(
    index: dict[str, Any],
    packages: list[str] | None = None,
    *,
    directories: list[str] | None = None,
    languages: list[str] | None = None,
) -> dict[str, Any]:
    """Cluster indexed modules and combine resolved imports and calls into directed edges.

    External, unresolved and heuristic relationships are excluded. Edge counts retain
    the number of indexed import/call occurrences while each module pair appears once.
    No repository access or re-resolution is needed.
    """
    modules = {module["id"]: module for module in index.get("modules", [])}
    symbols = {
        symbol["id"]: symbol
        for module in modules.values()
        for symbol in module.get("symbols", [])
    }
    symbols.update({symbol["id"]: symbol for symbol in index.get("symbols", [])})
    module_symbols: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for symbol in symbols.values():
        module_symbols[symbol["module"]].append(symbol)

    nodes = []
    paths = {}
    for module_id, module in sorted(modules.items()):
        path = module["path"]
        is_package = path.replace("\\", "/").rsplit("/", 1)[-1] == "__init__.py"
        package = module_id if is_package else module_id.rpartition(".")[0]
        normalized_path = path.replace("\\", "/")
        directory = normalized_path.rpartition("/")[0] or "."
        nodes.append(
            {
                "id": module_id,
                "name": module.get("name", module_id),
                "path": path,
                "directory": directory,
                "language": module.get("language", "python"),
                "package": package or "(root)",
                "symbols": sorted(
                    module_symbols[module_id],
                    key=lambda symbol: (symbol["lineno"], symbol["id"]),
                ),
                "lineno": 1,
                "source": module.get("source", ""),
            }
        )
        paths[path] = module_id

    dependencies: dict[tuple[str, str], dict[str, Any]] = {}

    def add_edge(source: str | None, target: str | None, kind: str) -> None:
        if source not in modules or target not in modules or source == target:
            return
        edge = dependencies.setdefault((source, target), {"kinds": set(), "count": 0})
        edge["kinds"].add(kind)
        edge["count"] += 1

    for module_id, module in modules.items():
        for imported in module.get("imports", []):
            if imported.get("resolved"):
                add_edge(module_id, imported.get("target"), "import")

    references = index.get("references")
    if references is None:
        references = [
            reference
            for module in modules.values()
            for reference in module.get("references", [])
        ]
    for reference in references:
        if not reference.get("resolved") or reference.get("confidence") == "heuristic":
            continue
        caller = symbols.get(reference.get("from"))
        callee = symbols.get(reference.get("to"))
        source = caller["module"] if caller else paths.get(reference.get("path"))
        if callee:
            add_edge(source, callee["module"], reference.get("kind", "call"))

    graph = {
        "name": index.get("name") or index.get("root") or "Repository",
        "nodes": nodes,
        "edges": [
            {
                "source": source,
                "target": target,
                "kinds": sorted(edge["kinds"]),
                "count": edge["count"],
            }
            for (source, target), edge in sorted(dependencies.items())
        ],
        "clusters": _clusters(nodes),
    }
    return filter_graph(graph, packages, directories=directories, languages=languages)
