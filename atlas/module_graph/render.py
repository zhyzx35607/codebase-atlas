"""Offline HTML rendering for module dependency graphs."""

from __future__ import annotations

from typing import Any

from codebase_atlas.architecture.render import render_html as render_architecture_html
from codebase_atlas.architecture.render import (
    render_mermaid as render_architecture_mermaid,
)


def render_mermaid(graph: dict[str, Any]) -> str:
    """Render a direct-dependency result using the architecture diagram format."""
    module = graph["module"]
    dependencies = graph["dependencies"]
    nodes = [module, *(dependency["module"] for dependency in dependencies)]
    node_ids = [node["id"] for node in nodes]
    diagram_graph = {
        "nodes": [{**node, "name": node["id"]} for node in nodes],
        "edges": [dependency["edge"] for dependency in dependencies],
        "clusters": [
            {"id": "module-dependencies", "name": "直接依赖", "nodes": node_ids}
        ],
    }
    return render_architecture_mermaid(diagram_graph)


def render_html(graph: dict[str, Any], source_root: str = ".") -> str:
    """Render a self-contained, filterable graph with links back to source files.

    The architecture renderer already provides the graph interaction used by
    ``atlas diagram``. Module graphs share its node and edge representation, so
    keeping one renderer preserves the established keyboard, filter, and source
    navigation behavior for both commands.
    """
    return render_architecture_html(graph, source_root=source_root)


__all__ = ["render_html", "render_mermaid"]
