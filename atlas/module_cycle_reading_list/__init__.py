"""List statically resolved dependency cycles through a selected module."""

from __future__ import annotations

from collections import defaultdict
from itertools import pairwise
from pathlib import Path
from typing import Any

from atlas.module_graph import direct_dependencies
from codebase_atlas.architecture.graph import build_graph, cycle_info
from codebase_atlas.indexer import index_project

_STATIC_BOUNDARY = (
    "仅覆盖解析器在项目内 Python 和 Rust 源码中确认的导入与符号关系；"
    "动态导入、反射、外部依赖和运行时关系不在范围内。"
)


def _valid_line(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


def _location_path(value: object) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    return value.replace("\\", "/")


def _edge_evidence(
    index: dict[str, Any],
) -> dict[tuple[str, str], list[dict[str, Any]]]:
    modules = {module["id"]: module for module in index.get("modules", [])}
    symbols = {
        symbol["id"]: symbol
        for module in modules.values()
        for symbol in module.get("symbols", [])
    }
    symbols.update({symbol["id"]: symbol for symbol in index.get("symbols", [])})
    paths = {
        module["path"]: module_id
        for module_id, module in modules.items()
        if module.get("path") is not None
    }
    evidence: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)

    def add(
        source: str | None,
        target: str | None,
        kind: str,
        path: object,
        line: object,
    ) -> None:
        if source not in modules or target not in modules or source == target:
            return
        evidence[(source, target)].append(
            {
                "kind": kind,
                "path": _location_path(path),
                "line": _valid_line(line),
            }
        )

    for module_id, module in modules.items():
        for imported in module.get("imports", []):
            if imported.get("resolved"):
                add(
                    module_id,
                    imported.get("target"),
                    "import",
                    module.get("path"),
                    imported.get("line"),
                )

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
            source_module = modules.get(source)
            add(
                source,
                callee["module"],
                reference.get("kind", "call"),
                reference.get("path") or (source_module or {}).get("path"),
                reference.get("line"),
            )

    for locations in evidence.values():
        locations.sort(
            key=lambda location: (
                str(location["kind"]),
                location["path"] or "",
                location["line"] or 0,
            )
        )
    return evidence


def _cycles_through(
    module_id: str,
    edges: list[dict[str, Any]],
    limit: int,
) -> tuple[list[list[str]], bool]:
    cyclic_nodes, cyclic_edges = cycle_info(edges)
    if module_id not in cyclic_nodes:
        return [], False

    adjacency: dict[str, list[str]] = defaultdict(list)
    for source, target in sorted(cyclic_edges):
        adjacency[source].append(target)

    cycles: list[list[str]] = []
    path = [module_id]
    blocked = {module_id}
    blockers: dict[str, set[str]] = defaultdict(set)
    closed = {module_id: False}
    stack: list[tuple[str, Any]] = [(module_id, iter(adjacency[module_id]))]
    while stack:
        current, neighbors = stack[-1]
        target = next(neighbors, None)
        if target is None:
            if closed[current]:
                pending = [current]
                while pending:
                    node = pending.pop()
                    if node in blocked:
                        blocked.remove(node)
                        pending.extend(blockers[node])
                        blockers[node].clear()
            else:
                for neighbor in adjacency[current]:
                    blockers[neighbor].add(current)
            stack.pop()
            path.pop()
            if stack and closed[current]:
                closed[stack[-1][0]] = True
            continue
        if target == module_id:
            cycles.append([*path, module_id])
            if len(cycles) > limit:
                return cycles[:limit], True
            closed[current] = True
            continue
        if target in blocked:
            continue
        blocked.add(target)
        closed[target] = False
        path.append(target)
        stack.append((target, iter(adjacency[target])))
    return cycles, False


def analyze(root: str | Path, module: str, limit: int = 10) -> dict[str, Any]:
    """Return simple directed dependency cycles that pass through ``module``.

    ``module`` accepts an indexed module ID or an exact project-relative path.
    Cycles are anchored at that module, ordered deterministically, and capped at
    ``limit`` results. Source locations come only from the same in-memory index
    used to build the dependency graph.
    """
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit 必须是大于 0 的整数")

    index = index_project(root)
    graph = build_graph(index)
    selected = direct_dependencies(graph, module)["module"]
    cycles, truncated = _cycles_through(selected["id"], graph["edges"], limit)
    evidence = _edge_evidence(index)
    graph_edges = {(edge["source"], edge["target"]): edge for edge in graph["edges"]}

    cycle_records = []
    for module_path in cycles:
        cycle_edges = []
        for source, target in pairwise(module_path):
            graph_edge = graph_edges[(source, target)]
            cycle_edges.append(
                {
                    "source": source,
                    "target": target,
                    "kinds": list(graph_edge["kinds"]),
                    "count": graph_edge["count"],
                    "locations": list(evidence.get((source, target), [])),
                }
            )
        cycle_records.append({"modules": module_path, "edges": cycle_edges})

    languages = {
        str(indexed_module.get("language", "python"))
        for indexed_module in index.get("modules", [])
    }
    return {
        "project": index.get("name") or index.get("root") or Path(root).name,
        "module": {
            "id": selected["id"],
            "path": selected.get("path"),
            "language": selected.get("language", "python"),
        },
        "analyzed_languages": sorted(
            languages, key=lambda value: (value.casefold(), value)
        ),
        "static_boundary": _STATIC_BOUNDARY,
        "limit": limit,
        "truncated": truncated,
        "cycles": cycle_records,
    }


def _location_label(location: dict[str, Any]) -> str:
    path = location.get("path")
    line = location.get("line")
    if path and line is not None:
        return f"{path}:{line}"
    if path:
        return f"{path}:行号不可用"
    return "源码位置不可用"


def _cycle_edge_label(edge: dict[str, Any]) -> str:
    kind_names = {
        "import": "导入",
        "call": "调用",
        "inheritance": "继承",
        "reference": "引用",
    }
    kinds = (
        "、".join(
            kind_names.get(str(kind), "其他依赖") for kind in edge.get("kinds", [])
        )
        or "依赖"
    )
    locations = edge.get("locations", [])
    location_text = "；".join(_location_label(location) for location in locations)
    if not location_text:
        location_text = "源码位置不可用"
    return (
        f"{edge['source']} → {edge['target']}"
        f"（{kinds}，{edge.get('count', 1)} 项；位置：{location_text}）"
    )


def _report_header(report: dict[str, Any]) -> list[str]:
    module = report["module"]
    path = module.get("path") or "路径不可用"
    languages = "、".join(report.get("analyzed_languages", [])) or "无"
    return [
        f"项目：{report.get('project', '未知项目')}",
        f"所选模块：{module['id']}（{path}）",
        f"分析语言：{languages}",
        f"静态分析边界：{report.get('static_boundary', _STATIC_BOUNDARY)}",
    ]


def render_text(report: dict[str, Any]) -> str:
    """Render the cycle reading list as Simplified Chinese terminal text."""
    cycles = report.get("cycles", [])
    lines = ["模块循环阅读清单", *_report_header(report), f"闭合循环（{len(cycles)}）"]
    if not cycles:
        lines.append(f"未发现经过 {report['module']['id']} 并回到该模块的依赖循环。")
    else:
        for index, cycle in enumerate(cycles, 1):
            lines.append(f"{index}. {' → '.join(cycle['modules'])}")
            lines.extend(f"   {_cycle_edge_label(edge)}" for edge in cycle["edges"])
    if report.get("truncated"):
        lines.append(
            f"结果已截断：最多显示 {report.get('limit', len(cycles))} 个循环。"
        )
    return "\n".join(lines) + "\n"


def render_markdown(report: dict[str, Any]) -> str:
    """Render the cycle reading list as a Markdown document."""
    cycles = report.get("cycles", [])
    lines = [
        "# 模块循环阅读清单",
        "",
        *[f"- {item}" for item in _report_header(report)],
        "",
    ]
    if not cycles:
        lines.append(f"未发现经过 {report['module']['id']} 并回到该模块的依赖循环。")
    else:
        lines.append(f"## 闭合循环（{len(cycles)}）")
        lines.append("")
        for index, cycle in enumerate(cycles, 1):
            lines.append(f"### 循环 {index}")
            lines.append("")
            lines.append(f"循环路径：{' → '.join(cycle['modules'])}")
            lines.extend(f"- {_cycle_edge_label(edge)}" for edge in cycle["edges"])
            lines.append("")
    if report.get("truncated"):
        lines.extend(
            [
                f"结果已截断：最多显示 {report.get('limit', len(cycles))} 个循环。",
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


__all__ = ["analyze", "render_markdown", "render_text"]
