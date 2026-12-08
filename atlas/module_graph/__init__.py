"""Build module dependency graphs from Python and Rust repositories."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from codebase_atlas.architecture.graph import build_graph, filter_graph
from codebase_atlas.indexer import index_project


def analyze(root: str | Path) -> dict[str, Any]:
    """Index a repository and return its resolved module dependency graph."""
    return build_graph(index_project(root))


__all__ = ["analyze", "build_graph", "filter_graph"]
