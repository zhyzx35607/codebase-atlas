"""Dependency-free architecture diagram exports."""

from __future__ import annotations

import html
import json
from pathlib import Path


def _source_location(node: dict) -> tuple[str, int]:
    symbols = node.get("symbols", [])
    first = symbols[0] if symbols else node
    return first.get("path", node["path"]), first.get("lineno", 1)


def render_mermaid(graph: dict) -> str:
    """Render a deterministic Mermaid flowchart grouped by package."""
    nodes = graph["nodes"]
    ids = {node["id"]: f"n{number}" for number, node in enumerate(nodes)}
    lines = ["flowchart LR"]
    for number, cluster in enumerate(graph["clusters"]):
        label = html.escape(cluster["name"], quote=True).replace("\n", " ")
        lines.append(f'  subgraph c{number}["{label}"]')
        for node in nodes:
            if node["id"] in cluster["nodes"]:
                name = html.escape(node["name"], quote=True).replace("\n", " ")
                lines.append(f'    {ids[node["id"]]}["{name}"]')
        lines.append("  end")
    for edge in graph["edges"]:
        lines.append(f"  {ids[edge['source']]} --> {ids[edge['target']]}")
    return "\n".join(lines) + "\n"


def render_svg(graph: dict) -> str:
    """Render package boxes and directed module dependencies as portable SVG."""
    positions = {}
    clusters = []
    y = 32
    for cluster in graph["clusters"]:
        members = [node for node in graph["nodes"] if node["id"] in cluster["nodes"]]
        height = 62 + ((len(members) + 2) // 3) * 88
        clusters.append((cluster, y, height))
        for number, node in enumerate(members):
            positions[node["id"]] = (
                52 + (number % 3) * 292,
                y + 48 + (number // 3) * 88,
            )
        y += height + 28
    height = max(210, y)
    esc = html.escape
    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="940" height="{height}" '
            f'viewBox="0 0 940 {height}" role="img" aria-labelledby="diagram-title">'
        ),
        f'<title id="diagram-title">{esc(graph.get("name", "Repository"))} architecture</title>',
        (
            '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" '
            'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            '<path d="M 0 0 L 10 5 L 0 10 z" fill="#778aa6"/></marker></defs>'
        ),
        (
            "<style>.cluster{fill:#f6f8fc;stroke:#d2dbea}.cluster-label{font:bold 14px system-ui;fill:#3e5673}"
            ".diagram-edge{fill:none;stroke:#91a1b7;stroke-width:1.7;marker-end:url(#arrow)}"
            ".diagram-node rect{fill:white;stroke:#9aacc5;stroke-width:1.5}"
            ".diagram-node text{font:13px system-ui;fill:#23364e}.diagram-node .node-meta{font:11px monospace;fill:#64748b}"
            ".diagram-node:hover rect,.diagram-node:focus rect{stroke:#2563eb;stroke-width:3}</style>"
        ),
    ]
    for cluster, top, size in clusters:
        package = esc(cluster["id"], quote=True)
        parts.append(
            f'<g data-package="{package}" class="diagram-cluster" data-top="{top}" data-height="{size}">'
            f'<rect class="cluster" x="28" y="{top}" width="884" height="{size}" rx="12"/>'
            f'<text class="cluster-label" x="48" y="{top + 26}">{esc(cluster["name"])}</text></g>'
        )
    for edge in graph["edges"]:
        sx, sy = positions[edge["source"]]
        tx, ty = positions[edge["target"]]
        if sy == ty:
            rightward = sx < tx
            sx += 252 if rightward else 0
            tx += 0 if rightward else 252
            sy += 32
            ty += 32
            route = f"M{sx},{sy} L{tx},{ty}"
        else:
            sx += 126
            tx += 126
            downward = sy < ty
            sy += 64 if downward else 0
            ty += 0 if downward else 64
            mid = (sy + ty) / 2
            route = f"M{sx},{sy} C{sx},{mid} {tx},{mid} {tx},{ty}"
        parts.append(
            f'<path class="diagram-edge" data-source="{esc(edge["source"], quote=True)}" '
            f'data-target="{esc(edge["target"], quote=True)}" d="{route}">'
            f"<title>{esc(edge['source'])} → {esc(edge['target'])} "
            f"({esc(', '.join(edge['kinds']))})</title></path>"
        )
    for node in graph["nodes"]:
        x, top = positions[node["id"]]
        name = node["name"]
        label = name if len(name) < 33 else name[:30] + "…"
        path, line = _source_location(node)
        location = f"{path}:{line}"
        short_location = location if len(location) < 36 else "…" + location[-33:]
        parts.append(
            f'<g class="diagram-node" data-node="{esc(node["id"], quote=True)}" '
            f'data-package="{esc(node["package"], quote=True)}" '
            f'aria-label="Open source for {esc(name, quote=True)}" transform="translate({x},{top})">'
            f"<title>{esc(name)} · {esc(path)}:{line}</title>"
            '<rect width="252" height="64" rx="8"/>'
            f'<text x="14" y="19">{esc(label)}</text>'
            f'<text class="node-meta" x="14" y="36">{esc(short_location)}</text>'
            f'<text class="node-meta" x="14" y="53">{len(node.get("symbols", []))} symbols'
            f" · {node.get('relationship_count', 0)} relationships</text></g>"
        )
    if not graph["nodes"]:
        parts.append(
            '<text x="32" y="64" font-family="system-ui" fill="#64748b">No modules match this package filter.</text>'
        )
    return "\n".join([*parts, "</svg>"]) + "\n"


def render_html(graph: dict, source_root: str = ".") -> str:
    """Create an offline diagram with embedded source and no network dependencies."""
    assets = Path(__file__).parent
    data = (
        json.dumps({**graph, "source_root": source_root}, ensure_ascii=True)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    title = html.escape(graph.get("name", "Repository"))
    css = (assets / "diagram.css").read_text(encoding="utf-8")
    script = (assets / "diagram.js").read_text(encoding="utf-8")
    return f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Atlas architecture</title><style>{css}</style></head>
<body><header><a class="brand" href="#">ATLAS <span>/ architecture</span></a><span class="privacy">Offline · source included</span></header>
<main><div class="heading"><div><p class="eyebrow">REPOSITORY BLUEPRINT</p><h1>{title}</h1>
<p>Follow module dependencies, then open the source behind each node.</p></div><div class="exports">
<button type="button" id="export-mermaid">Export Mermaid</button><button type="button" id="export-svg">Export SVG</button></div></div>
<div class="toolbar"><label for="package-filter">Package <select id="package-filter"><option value="">All packages</option></select></label>
<label for="directory-filter">Directory <select id="directory-filter"><option value="">All directories</option></select></label>
<label for="language-filter">Language <select id="language-filter"><option value="">All languages</option></select></label>
<span id="diagram-summary" aria-live="polite"></span><span class="legend"><i></i> Selected <i class="incoming"></i> Imported by <i class="outgoing"></i> Depends on</span></div>
<div class="workspace"><section class="diagram-panel" aria-label="Architecture diagram"><div id="diagram">{render_svg(graph)}</div>
<p class="diagram-hint">Arrows point from a module to its dependency. Click a node or press Enter to open source.</p></section>
<aside id="source-panel" aria-label="Module source"><p class="eyebrow">SOURCE INSPECTOR</p><h2 id="source-title">Select a module</h2>
<p id="source-location">Choose a node to inspect its symbols and dependencies.</p><a id="source-link" hidden target="_blank" rel="noopener">Open source file</a><div id="dependencies"></div><nav id="symbol-list" aria-label="Module symbols"></nav>
<pre id="source-code" tabindex="0"></pre></aside></div></main>
<script id="diagram-data" type="application/json">{data}</script><script>{script}</script></body></html>
"""
