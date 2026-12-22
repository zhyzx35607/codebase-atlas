"""Readable Mermaid exports for resolved project module dependencies."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from atlas.module_graph import analyze as analyze_module_graph
from codebase_atlas.architecture.render import render_mermaid as _render_mermaid


def analyze(root: str | Path) -> dict[str, Any]:
    """Build a dependency graph and retain source parse failures for reporting."""
    return analyze_module_graph(root)


def render_mermaid(graph: dict[str, Any]) -> str:
    """Label the indexed module graph with its direct dependency counts."""
    if not graph["nodes"]:
        return 'flowchart LR\n  empty["未识别到可分析的 Python 或 Rust 模块"]\n'

    relationships = {(edge["source"], edge["target"]) for edge in graph["edges"]}
    outgoing = Counter(source for source, _ in relationships)
    incoming = Counter(target for _, target in relationships)
    nodes = []
    for node in graph["nodes"]:
        module_id = node["id"]
        label = (
            f"{module_id} · 直接依赖 {outgoing[module_id]}"
            f" · 被依赖 {incoming[module_id]}"
        )
        if not outgoing[module_id]:
            label += " · 无已解析的项目内直接依赖"
        nodes.append({**node, "name": label})

    return _render_mermaid({**graph, "nodes": nodes})
