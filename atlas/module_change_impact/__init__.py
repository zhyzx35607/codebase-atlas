"""Report downstream module impact for a set of changed files."""

from __future__ import annotations

import json
import posixpath
from collections import defaultdict, deque
from typing import Any

from codebase_atlas.architecture.graph import build_graph


def _normalize(value: str) -> str:
    normalized = posixpath.normpath(value.replace("\\", "/"))
    return "" if normalized == "." and not value else normalized


def _paths_to_changed(
    changed_module: str,
    reverse_edges: dict[str, set[str]],
) -> dict[str, list[str]]:
    paths = {changed_module: [changed_module]}
    queue = deque([changed_module])
    while queue:
        current = queue.popleft()
        for dependent in sorted(reverse_edges.get(current, ())):
            if dependent in paths:
                continue
            paths[dependent] = [dependent, *paths[current]]
            queue.append(dependent)
    return paths


def analyze(index: dict[str, Any], changed_files: list[str]) -> dict[str, Any]:
    """Find modules transitively depending on changed paths or module IDs."""
    graph = build_graph(index)
    nodes = {
        str(node["id"]): node
        for node in graph.get("nodes", [])
        if isinstance(node, dict) and node.get("id") is not None
    }
    nodes_by_path: dict[str, list[str]] = defaultdict(list)
    nodes_by_normalized_id: dict[str, list[str]] = defaultdict(list)
    for module_id, node in nodes.items():
        path = node.get("path")
        if path is not None:
            nodes_by_path[_normalize(str(path))].append(module_id)
        nodes_by_normalized_id[_normalize(module_id)].append(module_id)

    normalized_files = sorted({_normalize(str(path)) for path in changed_files})
    changed_ids: set[str] = set()
    unmatched_files: list[str] = []
    for path in normalized_files:
        matches = nodes_by_path.get(path) or nodes_by_normalized_id.get(path)
        if matches:
            changed_ids.update(matches)
        else:
            unmatched_files.append(path)

    changed_modules = [nodes[module_id] for module_id in sorted(changed_ids)]
    reverse_edges: dict[str, set[str]] = defaultdict(set)
    for edge in graph.get("edges", []):
        if not isinstance(edge, dict):
            continue
        source = edge.get("source")
        target = edge.get("target")
        if source in nodes and target in nodes and source != target:
            reverse_edges[target].add(source)

    impacts = []
    for changed_module in sorted(changed_ids):
        paths = _paths_to_changed(changed_module, reverse_edges)
        for module_id, path in paths.items():
            if module_id == changed_module:
                continue
            impacts.append(
                {
                    "module": nodes[module_id],
                    "changed_module": changed_module,
                    "path": path,
                }
            )
    impacts.sort(
        key=lambda impact: (
            impact["module"]["id"],
            impact["changed_module"],
            tuple(impact["path"]),
        )
    )

    return {
        "changed_files": normalized_files,
        "changed_modules": changed_modules,
        "unmatched_files": sorted(unmatched_files),
        "impacts": impacts,
    }


def render_text(report: dict[str, Any]) -> str:
    changed_files = report.get("changed_files", [])
    changed_modules = report.get("changed_modules", [])
    impacts = report.get("impacts", [])
    lines = [f"变更文件（{len(changed_files)}）"]
    lines.extend(f"  {path}" for path in changed_files)
    if not changed_files:
        lines.append("  未检测到变更文件。")

    lines.append(f"匹配模块（{len(changed_modules)}）")
    if changed_modules:
        lines.extend(
            f"  {module['id']}（{module.get('path', '路径未知')}）"
            for module in changed_modules
        )
    else:
        lines.append("  未找到与变更文件匹配的模块。")

    unmatched_files = report.get("unmatched_files", [])
    if unmatched_files:
        lines.append(f"未匹配文件（{len(unmatched_files)}）")
        lines.extend(f"  {path}" for path in unmatched_files)

    impacted_modules = {impact["module"]["id"] for impact in impacts}
    lines.append(f"受影响下游模块（{len(impacted_modules)}）")
    if impacts:
        for impact in impacts:
            module = impact["module"]
            path = " → ".join(impact["path"])
            lines.append(
                f"  {module['id']}（{module.get('path', '路径未知')}）："
                f"受变更模块 {impact['changed_module']} 影响；依赖路径：{path}"
            )
    else:
        lines.append("  未发现依赖变更模块的下游模块。")
    return "\n".join(lines) + "\n"


def render_markdown(report: dict[str, Any]) -> str:
    changed_files = report.get("changed_files", [])
    changed_modules = report.get("changed_modules", [])
    impacts = report.get("impacts", [])
    lines = ["# 模块变更影响", "", f"## 变更文件（{len(changed_files)}）"]
    if changed_files:
        lines.extend(f"- `{path}`" for path in changed_files)
    else:
        lines.append("- 未检测到变更文件。")

    lines.extend(["", f"## 匹配模块（{len(changed_modules)}）"])
    if changed_modules:
        lines.extend(
            f"- `{module['id']}`（`{module.get('path', '路径未知')}`）"
            for module in changed_modules
        )
    else:
        lines.append("- 未找到与变更文件匹配的模块。")

    unmatched_files = report.get("unmatched_files", [])
    if unmatched_files:
        lines.extend(["", f"## 未匹配文件（{len(unmatched_files)}）"])
        lines.extend(f"- `{path}`" for path in unmatched_files)

    impacted_modules = {impact["module"]["id"] for impact in impacts}
    lines.extend(["", f"## 受影响下游模块（{len(impacted_modules)}）"])
    if impacts:
        for impact in impacts:
            module = impact["module"]
            path = " → ".join(f"`{module_id}`" for module_id in impact["path"])
            lines.append(
                f"- `{module['id']}`（`{module.get('path', '路径未知')}`）："
                f"受变更模块 `{impact['changed_module']}` 影响；依赖路径：{path}"
            )
    else:
        lines.append("- 未发现依赖变更模块的下游模块。")
    return "\n".join(lines) + "\n"


def render_json(report: dict[str, Any]) -> str:
    """Serialize an impact report as a readable JSON document."""
    return json.dumps(report, ensure_ascii=False, indent=2) + "\n"


__all__ = ["analyze", "render_json", "render_markdown", "render_text"]
