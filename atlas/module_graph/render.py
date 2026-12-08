"""Offline HTML rendering for module dependency graphs."""

from __future__ import annotations

from typing import Any

from codebase_atlas.architecture.render import render_html as render_architecture_html


def render_html(graph: dict[str, Any], source_root: str = ".") -> str:
    """Render a self-contained, filterable graph with links back to source files.

    The architecture renderer already provides the graph interaction used by
    ``atlas diagram``. Module graphs share its node and edge representation, so
    keeping one renderer preserves the established keyboard, filter, and source
    navigation behavior for both commands.
    """
    return render_architecture_html(graph, source_root=source_root)
