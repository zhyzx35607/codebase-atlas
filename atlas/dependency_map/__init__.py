"""Public module dependency map API.

This package reuses Atlas's indexed module graph and the established offline
HTML renderer so the dependency-map command and existing graph features stay
consistent.
"""

from atlas.module_graph import analyze
from atlas.module_graph.render import render_html
from codebase_atlas.dependency_map import render_mermaid

__all__ = ["analyze", "render_html", "render_mermaid"]
