"""Focused static module dependency reports from an existing Atlas index."""

from __future__ import annotations

from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from atlas.module_graph import direct_dependencies
from codebase_atlas.architecture.graph import build_graph, filter_graph
from codebase_atlas.architecture.render import render_mermaid
from codebase_atlas.indexer import _read_atlas_index


def build_focused_map(
    index: dict[str, Any],
    module: str,
    *,
    direction: str = "dependencies",
    depth: int = 1,
) -> dict[str, Any]:
    """Select a directed, depth-limited induced subgraph without reading sources."""
    if direction not in {"dependencies", "dependents"}:
        raise ValueError(
            "展开方向必须为 dependencies（依赖项）或 dependents（依赖方）。"
        )
    if isinstance(depth, bool) or not isinstance(depth, int) or depth < 0:
        raise ValueError("展开层数必须是大于或等于 0 的整数。")

    graph = build_graph(index)
    center = direct_dependencies(graph, module)["module"]
    center_id = center["id"]
    neighbors: dict[str, list[str]] = defaultdict(list)
    for edge in graph["edges"]:
        source, target = edge["source"], edge["target"]
        if direction == "dependents":
            source, target = target, source
        neighbors[source].append(target)
    for adjacent in neighbors.values():
        adjacent.sort()

    distances = {center_id: 0}
    parents: dict[str, str] = {}
    pending = deque([center_id])
    while pending:
        current = pending.popleft()
        if distances[current] >= depth:
            continue
        for neighbor in neighbors.get(current, []):
            if neighbor in distances:
                continue
            distances[neighbor] = distances[current] + 1
            parents[neighbor] = current
            pending.append(neighbor)

    focused = filter_graph(
        {
            **graph,
            "nodes": [node for node in graph["nodes"] if node["id"] in distances],
        }
    )
    paths = []
    for module_id in sorted(parents, key=lambda item: (distances[item], item)):
        path = [module_id]
        while path[-1] != center_id:
            path.append(parents[path[-1]])
        if direction == "dependencies":
            path.reverse()
        paths.append(path)

    mermaid = render_mermaid(
        {
            **focused,
            "nodes": [{**node, "name": node["id"]} for node in graph["nodes"]],
        }
    )
    return {
        **focused,
        "module": next(node for node in focused["nodes"] if node["id"] == center_id),
        "direction": direction,
        "depth": depth,
        "distances": dict(sorted(distances.items())),
        "paths": paths,
        "mermaid": mermaid,
    }


def analyze(
    atlas: str | Path,
    module: str,
    *,
    direction: str = "dependencies",
    depth: int = 1,
) -> dict[str, Any]:
    """Read an existing index directory or JSON file and build a focused report."""
    try:
        _, _, index = _read_atlas_index(atlas)
    except ValueError as error:
        raise ValueError(
            f"无法读取 Atlas 索引：{atlas}。请提供索引目录或有效的索引 JSON 文件。"
        ) from error
    except TypeError as error:
        raise TypeError(
            "Atlas 索引格式无效：需要包含 modules 列表的 JSON 对象。"
        ) from error
    return build_focused_map(index, module, direction=direction, depth=depth)


def _code(value: Any) -> str:
    text = str(value).replace("\r", " ").replace("\n", " ").replace("|", "\\|")
    delimiter = "`"
    while delimiter in text:
        delimiter += "`"
    return f"{delimiter} {text} {delimiter}" if "`" in text else f"`{text}`"


def _location(node: dict[str, Any]) -> str:
    return f"{node['path']}:{node.get('lineno', 1)}"


def render_markdown(report: dict[str, Any]) -> str:
    """Render a Chinese report with an embedded Mermaid graph and source paths."""
    center = report["module"]
    direction_name = "依赖项" if report["direction"] == "dependencies" else "依赖方"
    nodes = {node["id"]: node for node in report["nodes"]}
    lines = [
        "# 聚焦模块静态依赖图",
        "",
        f"- 中心模块：{_code(center['id'])}",
        f"- 源码位置：{_code(_location(center))}",
        f"- 展开方向：{_code(report['direction'])}（{direction_name}）",
        f"- 最大层数：{report['depth']}",
        f"- 范围：{len(nodes)} 个模块，{len(report['edges'])} 条静态模块依赖关系",
        "",
        "箭头始终表示“依赖方 → 被依赖方”；查找依赖方时也保持原始依赖方向。",
        "",
        "## Mermaid 图",
        "",
        "```mermaid",
        report["mermaid"].rstrip("\n"),
        "```",
        "",
    ]
    if not report["edges"]:
        lines.extend(
            ["所选方向与层数范围内没有已解析的项目内模块关系，仍保留中心模块。", ""]
        )
    lines.extend(
        [
            "## 模块与源码路径",
            "",
            "| 模块 | 源码位置 | 距中心层数 |",
            "| --- | --- | --- |",
        ]
    )
    for node in report["nodes"]:
        lines.append(
            f"| {_code(node['id'])} | {_code(_location(node))} "
            f"| {report['distances'][node['id']]} |"
        )
    lines.extend(["", "## 路径清单", ""])
    if report["paths"]:
        lines.append("每个可达模块展示一条最短静态路径；箭头仍表示原始依赖方向。")
        lines.append("")
        for path in report["paths"]:
            lines.append(
                "- " + " → ".join(_code(_location(nodes[item])) for item in path)
            )
    else:
        lines.append(f"- {_code(_location(center))}（仅中心模块）")
    lines.extend(
        [
            "",
            "## 静态分析边界",
            "",
            "- 仅使用已有索引内已解析的 Python/Rust 项目内导入、调用或引用关系；不重新扫描源码。",
            "- 范围包含所选节点之间的全部静态关系，包括环和跨分支关系；层数按所选方向的最短模块距离计算。",
            "- 这不是完整运行时调用图，也不表示实际执行顺序或运行时行为保证。",
            "- 动态导入、反射、插件发现、配置驱动加载、生成代码，以及未解析、启发式或外部依赖可能缺失。",
            "- 索引可能陈旧；需要反映源码变更时，请先重新扫描。",
            "",
        ]
    )
    return "\n".join(lines)


__all__ = ["analyze", "build_focused_map", "render_markdown"]
