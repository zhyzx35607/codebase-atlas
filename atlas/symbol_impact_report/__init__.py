"""Read-only symbol impact reports backed by a serialized Atlas index."""

from __future__ import annotations

from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from codebase_atlas.indexer import _read_atlas_index

__all__ = ["analyze", "render_markdown", "render_text"]


def _symbol_names(symbol: dict[str, Any]) -> set[str]:
    module = str(symbol.get("module", ""))
    qualname = str(symbol.get("qualname", symbol.get("name", "")))
    return {
        str(symbol.get("id", "")),
        str(symbol.get("name", "")),
        qualname,
        f"{module}.{qualname}" if module else qualname,
    }


def _find_symbol(data: dict[str, Any], query: str) -> dict[str, Any]:
    symbols = [item for item in data.get("symbols", []) if isinstance(item, dict)]
    folded_query = query.casefold()
    matches = [
        item
        for item in symbols
        if query in _symbol_names(item)
        or folded_query in {name.casefold() for name in _symbol_names(item)}
    ]
    if not matches:
        raise ValueError(f"未找到符号：{query}（项目：{data.get('root', '未知')}）")
    if len(matches) > 1:
        choices = "、".join(
            f"{item.get('module', '')}.{item.get('qualname', item.get('name', ''))}"
            f"（{item.get('path', '?')}:{item.get('lineno', '?')}）"
            for item in matches[:8]
        )
        raise ValueError(f"符号名 {query!r} 有歧义，请使用限定名：{choices}")
    return matches[0]


def _node(symbol: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": symbol.get("id"),
        "name": symbol.get("name"),
        "qualname": symbol.get("qualname"),
        "kind": symbol.get("kind"),
        "module": symbol.get("module"),
        "path": symbol.get("path"),
        "line": symbol.get("lineno", symbol.get("line")),
    }


def _reference_source(reference: dict[str, Any]) -> str:
    return str(
        reference.get(
            "call_source", reference.get("source", reference.get("target", ""))
        )
    ).strip()


def _edge(
    reference: dict[str, Any],
    symbols: dict[str, dict[str, Any]],
    relation: str,
    depth: int,
) -> dict[str, Any]:
    source_id = reference.get("from")
    target_id = reference.get("to")
    return {
        "caller": _node(symbols[source_id]),
        "callee": _node(symbols[target_id]),
        "path": str(reference.get("path", "")),
        "line": reference.get("line"),
        "relation_type": str(reference.get("kind", "reference")),
        "relation": relation,
        "depth": depth,
        "confidence": str(reference.get("confidence", "static")),
        "source": _reference_source(reference),
    }


def _walk(
    root_id: str,
    graph: dict[str, list[dict[str, Any]]],
    symbols: dict[str, dict[str, Any]],
    relation: str,
    depth_limit: int,
) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    visited = {root_id}
    queue = deque([(root_id, 0)])
    seen_edges: set[tuple[Any, ...]] = set()
    while queue:
        current, distance = queue.popleft()
        if distance >= depth_limit:
            continue
        for reference in graph.get(current, []):
            source_id = reference.get("from")
            target_id = reference.get("to")
            neighbor = source_id if relation == "caller" else target_id
            if not isinstance(neighbor, str) or neighbor not in symbols:
                continue
            next_depth = distance + 1
            key = (
                source_id,
                target_id,
                reference.get("path"),
                reference.get("line"),
                reference.get("kind"),
                _reference_source(reference),
            )
            if key not in seen_edges:
                found.append(_edge(reference, symbols, relation, next_depth))
                seen_edges.add(key)
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append((neighbor, next_depth))
    return sorted(
        found,
        key=lambda item: (
            item["depth"],
            item["path"],
            item["line"] if isinstance(item["line"], int) else 0,
            item["caller"]["id"] or "",
            item["callee"]["id"] or "",
        ),
    )


def analyze(
    project: str | Path,
    symbol_query: str,
    *,
    index_path: str | Path | None = None,
    depth: int = 1,
) -> dict[str, Any]:
    """Analyze a symbol using only the supplied or default serialized index."""
    if depth < 1:
        raise ValueError("depth 必须是大于 0 的整数")
    project_path = Path(project).expanduser().resolve()
    atlas_path = (
        Path(index_path).expanduser()
        if index_path is not None
        else project_path / ".atlas"
    )
    _, _, data = _read_atlas_index(atlas_path)
    root = _find_symbol(data, symbol_query)
    symbols = {
        str(item["id"]): item
        for item in data.get("symbols", [])
        if isinstance(item, dict) and item.get("id") is not None
    }
    root_id = str(root["id"])
    incoming: dict[str, list[dict[str, Any]]] = defaultdict(list)
    outgoing: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unresolved_references: list[dict[str, Any]] = []

    for reference in data.get("references", []):
        if not isinstance(reference, dict) or reference.get("kind") != "call":
            continue
        source_id = reference.get("from")
        target_id = reference.get("to")
        if (
            reference.get("resolved") is True
            and reference.get("confidence") == "static"
            and source_id in symbols
            and target_id in symbols
        ):
            outgoing[str(source_id)].append(reference)
            incoming[str(target_id)].append(reference)
        elif source_id == root_id or (
            target_id == root_id
            and reference.get("resolved") is True
            and source_id in symbols
        ):
            is_potential_caller = target_id == root_id and source_id != root_id
            unresolved_references.append(
                {
                    "caller": _node(symbols[source_id]),
                    "target": str(reference.get("target", "")),
                    "path": str(reference.get("path", "")),
                    "line": reference.get("line"),
                    "relation_type": str(reference.get("kind", "call")),
                    "relation": "caller" if is_potential_caller else "callee",
                    "confidence": str(reference.get("confidence", "unresolved")),
                    "source": _reference_source(reference),
                }
            )

    callers = _walk(root_id, incoming, symbols, "caller", depth)
    callees = _walk(root_id, outgoing, symbols, "callee", depth)
    unresolved_references.sort(
        key=lambda item: (
            item["path"],
            item["line"] if isinstance(item["line"], int) else 0,
            item["target"],
        )
    )
    affected_locations: dict[tuple[str, Any, str, str], dict[str, Any]] = {}
    for edge in [*callers, *callees]:
        key = (edge["path"], edge["line"], edge["relation_type"], edge["relation"])
        affected_locations[key] = {
            "path": edge["path"],
            "line": edge["line"],
            "relation_type": edge["relation_type"],
            "relation": edge["relation"],
        }
    for reference in unresolved_references:
        key = (
            reference["path"],
            reference["line"],
            reference["relation_type"],
            reference["relation"],
        )
        affected_locations[key] = {
            "path": reference["path"],
            "line": reference["line"],
            "relation_type": reference["relation_type"],
            "relation": reference["relation"],
        }
    affected_files = sorted(
        affected_locations.values(),
        key=lambda item: (
            item["path"],
            item["line"] if isinstance(item["line"], int) else 0,
            item["relation_type"],
            item["relation"],
        ),
    )

    return {
        "project": str(data.get("root", project_path.name)),
        "symbol": _node(root),
        "depth": depth,
        "callers": callers,
        "callees": callees,
        "unresolved_references": unresolved_references,
        "affected_files": affected_files,
    }


def render_text(report: dict[str, Any]) -> str:
    symbol = report["symbol"]
    lines = [
        f"符号影响报告：{symbol.get('module')}.{symbol.get('qualname')}",
        f"目标位置：{symbol.get('path')}:{symbol.get('line')}",
        f"展开深度：{report['depth']}",
        "",
    ]
    for key, title, field in (
        ("callers", "调用者", "caller"),
        ("callees", "被调用者", "callee"),
    ):
        lines.append(f"{title}：")
        if report[key]:
            for edge in report[key]:
                node = edge[field]
                lines.append(
                    f"  {node.get('module')}.{node.get('qualname')}"
                    f"（{edge['path']}:{edge['line']}，关系类型：{edge['relation_type']}，"
                    f"第 {edge['depth']} 层）"
                )
        else:
            lines.append("  无。")
    lines.append("未解析引用：")
    if report["unresolved_references"]:
        for item in report["unresolved_references"]:
            relation = (
                "潜在调用者" if item["relation"] == "caller" else "潜在被调用者"
            )
            lines.append(
                f"  {item['target']}（{item['path']}:{item['line']}，"
                f"关系类型：{item['relation_type']}，关系：{relation}，"
                f"置信度：{item['confidence']}）"
            )
    else:
        lines.append("  无。")
    lines.append("受影响位置：")
    if report["affected_files"]:
        for item in report["affected_files"]:
            lines.append(
                f"  {item['path']}:{item['line']}（关系类型：{item['relation_type']}，"
                f"关系：{item['relation']}）"
            )
    else:
        lines.append("  无。")
    return "\n".join(lines) + "\n"


def render_markdown(report: dict[str, Any]) -> str:
    symbol = report["symbol"]
    lines = [
        f"# 符号影响报告：`{symbol.get('qualname')}`",
        "",
        f"- 项目：`{report['project']}`",
        f"- 目标位置：[`{symbol.get('path')}:{symbol.get('line')}`]"
        f"(<{symbol.get('path')}#L{symbol.get('line')}>)",
        f"- 展开深度：`{report['depth']}`",
    ]
    for key, title, field in (
        ("callers", "调用者", "caller"),
        ("callees", "被调用者", "callee"),
    ):
        lines.extend(["", f"## {title}"])
        if report[key]:
            for edge in report[key]:
                node = edge[field]
                lines.append(
                    f"- `{node.get('module')}.{node.get('qualname')}` — "
                    f"[`{edge['path']}:{edge['line']}`](<{edge['path']}#L{edge['line']}>)；"
                    f"关系类型：`{edge['relation_type']}`；"
                    f"关系：`{edge['relation']}`；深度：`{edge['depth']}`"
                )
        else:
            lines.append("- 无。")
    lines.extend(["", "## 未解析引用"])
    if report["unresolved_references"]:
        for item in report["unresolved_references"]:
            relation = (
                "潜在调用者" if item["relation"] == "caller" else "潜在被调用者"
            )
            lines.append(
                f"- `{item['target']}` — "
                f"[`{item['path']}:{item['line']}`](<{item['path']}#L{item['line']}>)；"
                f"关系类型：`{item['relation_type']}`；关系：{relation}；"
                f"置信度：`{item['confidence']}`"
            )
    else:
        lines.append("- 无。")
    lines.extend(["", "## 受影响文件与位置"])
    if report["affected_files"]:
        for item in report["affected_files"]:
            lines.append(
                f"- [`{item['path']}:{item['line']}`](<{item['path']}#L{item['line']}>) — "
                f"关系类型：`{item['relation_type']}`；关系：`{item['relation']}`"
            )
    else:
        lines.append("- 无。")
    return "\n".join(lines) + "\n"
