"""Query direct callers and dependent modules from an existing Atlas index."""

from __future__ import annotations

import posixpath
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from codebase_atlas.architecture.graph import build_graph
from codebase_atlas.indexer import _read_atlas_index

__all__ = ["analyze", "render_markdown", "render_text"]


def _normalize_path(value: str | Path) -> str:
    return posixpath.normpath(str(value).replace("\\", "/")).removeprefix("./")


def _index_symbols(data: dict[str, Any]) -> list[dict[str, Any]]:
    symbols = data.get("symbols")
    if isinstance(symbols, list) and symbols:
        return [symbol for symbol in symbols if isinstance(symbol, dict)]
    return [
        symbol
        for module in data.get("modules", [])
        if isinstance(module, dict)
        for symbol in module.get("symbols", [])
        if isinstance(symbol, dict)
    ]


def _references(data: dict[str, Any]) -> list[dict[str, Any]]:
    references = (
        [
            reference
            for reference in data.get("references", [])
            if isinstance(reference, dict)
        ]
        if isinstance(data.get("references"), list)
        else []
    )
    references.extend(
        reference
        for module in data.get("modules", [])
        if isinstance(module, dict)
        for reference in module.get("references", [])
        if isinstance(reference, dict)
    )
    unique: list[dict[str, Any]] = []
    seen: set[tuple[str, ...]] = set()
    for reference in references:
        identity = tuple(
            str(reference.get(field, ""))
            for field in (
                "from",
                "to",
                "target",
                "kind",
                "path",
                "line",
                "resolved",
                "confidence",
                "call_source",
                "source",
            )
        )
        if identity in seen:
            continue
        seen.add(identity)
        unique.append(reference)
    return unique


def _qualified_name(symbol: dict[str, Any]) -> str:
    module = str(symbol.get("module") or "")
    qualname = str(symbol.get("qualname") or symbol.get("name") or "")
    return f"{module}.{qualname}" if module else qualname


def _find_symbol(symbols: list[dict[str, Any]], query: str) -> dict[str, Any]:
    query_folded = query.casefold()
    matches = [
        symbol
        for symbol in symbols
        if query
        in {
            str(value)
            for value in (
                symbol.get("id"),
                symbol.get("name"),
                symbol.get("qualname"),
                _qualified_name(symbol),
            )
            if value is not None
        }
        or query_folded
        in {
            str(value).casefold()
            for value in (
                symbol.get("id"),
                symbol.get("name"),
                symbol.get("qualname"),
                _qualified_name(symbol),
            )
            if value is not None
        }
    ]
    if not matches:
        raise ValueError(f"未找到符号：{query}")
    if len(matches) > 1:
        choices = "、".join(
            f"{_qualified_name(symbol)}（{symbol.get('path', '?')}:{symbol.get('lineno', '?')}）"
            for symbol in matches[:8]
        )
        raise ValueError(f"符号名 {query!r} 有歧义，请使用限定名：{choices}")
    return matches[0]


def _symbol_label(symbol: dict[str, Any]) -> str:
    return _qualified_name(symbol) or str(symbol.get("id") or "未知符号")


def _line(value: Any, fallback: int = 1) -> int:
    try:
        return int(value or fallback)
    except (TypeError, ValueError):
        return fallback


def _direct_callers(
    targets: list[dict[str, Any]],
    symbols: list[dict[str, Any]],
    references: list[dict[str, Any]],
    module_by_path: dict[str, str],
) -> list[dict[str, Any]]:
    target_ids = {str(symbol.get("id")) for symbol in targets if symbol.get("id")}
    symbols_by_id = {
        str(symbol["id"]): symbol for symbol in symbols if symbol.get("id") is not None
    }
    callers: dict[tuple[str, int, str, str], dict[str, Any]] = {}
    for reference in references:
        if (
            reference.get("kind") != "call"
            or reference.get("resolved") is not True
            or reference.get("confidence") != "static"
            or str(reference.get("to") or "") not in target_ids
        ):
            continue
        path = str(reference.get("path") or "")
        call_line = _line(reference.get("line"))
        source = str(reference.get("call_source") or reference.get("source") or "")
        caller_symbol = symbols_by_id.get(str(reference.get("from") or ""))
        if caller_symbol:
            caller_module = str(caller_symbol.get("module") or "")
            caller_name = _symbol_label(caller_symbol)
            caller_path = str(caller_symbol.get("path") or path)
            caller_line = _line(caller_symbol.get("lineno", caller_symbol.get("line")))
        else:
            caller_module = module_by_path.get(_normalize_path(path), "")
            caller_name = f"{caller_module}.<module>" if caller_module else "模块级代码"
            caller_path = path
            caller_line = call_line
        identity = (path, call_line, caller_name, source)
        callers[identity] = {
            "caller": caller_name,
            "caller_module": caller_module,
            "caller_path": caller_path,
            "caller_line": caller_line,
            "path": path,
            "line": call_line,
            "source": source,
            "target": str(reference.get("to") or ""),
        }
    return sorted(
        callers.values(),
        key=lambda caller: (
            caller["path"],
            caller["line"],
            caller["caller"],
            caller["source"],
        ),
    )


def _uncertain_references(
    targets: list[dict[str, Any]],
    symbols: list[dict[str, Any]],
    references: list[dict[str, Any]],
    module_by_path: dict[str, str],
    target_modules: set[str],
) -> list[dict[str, Any]]:
    target_ids = {str(symbol.get("id")) for symbol in targets if symbol.get("id")}
    target_by_id = {
        str(symbol["id"]): symbol for symbol in targets if symbol.get("id") is not None
    }
    symbols_by_id = {
        str(symbol["id"]): symbol for symbol in symbols if symbol.get("id") is not None
    }
    target_paths = {
        _normalize_path(str(symbol.get("path") or ""))
        for symbol in targets
        if symbol.get("path")
    }
    target_paths.update(
        path for path, module in module_by_path.items() if module in target_modules
    )
    results: dict[tuple[str, str, int, str, str, str], dict[str, Any]] = {}

    for reference in references:
        if reference.get("kind", "call") != "call":
            continue
        resolved = reference.get("resolved") is True
        confidence = str(
            reference.get("confidence") or ("static" if resolved else "unresolved")
        )
        if resolved and confidence == "static":
            continue

        path = str(reference.get("path") or "")
        normalized_path = _normalize_path(path)
        call_line = _line(reference.get("line"))
        source = str(reference.get("call_source") or reference.get("source") or "")
        caller_id = str(reference.get("from") or "")
        caller_symbol = symbols_by_id.get(caller_id)
        caller_module = ""
        if caller_symbol:
            caller_module = str(caller_symbol.get("module") or "")
            caller_name = _symbol_label(caller_symbol)
            caller_path = str(caller_symbol.get("path") or path)
            caller_line = _line(caller_symbol.get("lineno", caller_symbol.get("line")))
        else:
            caller_module = module_by_path.get(normalized_path, "")
            caller_name = f"{caller_module}.<module>" if caller_module else "模块级代码"
            caller_path = path
            caller_line = call_line

        incoming_target_id = str(reference.get("to") or "")
        directions: list[tuple[str, str]] = []
        if incoming_target_id in target_ids:
            directions.append(("incoming", "target_id"))
        if caller_id in target_ids:
            directions.append(("outgoing", "source_id"))
        elif not caller_id and normalized_path in target_paths:
            directions.append(("outgoing", "module_path"))
        elif caller_id in target_modules and caller_symbol is None:
            directions.append(("outgoing", "module_id"))

        for direction, matched_by in directions:
            target_symbol = target_by_id.get(incoming_target_id)
            if direction == "incoming" and target_symbol:
                target_name = _symbol_label(target_symbol)
            else:
                outgoing_symbol = symbols_by_id.get(incoming_target_id)
                target_name = (
                    _symbol_label(outgoing_symbol)
                    if outgoing_symbol
                    else str(
                        reference.get("target") or incoming_target_id or "未知目标"
                    )
                )
            item = {
                "direction": direction,
                "matched_by": matched_by,
                "caller": caller_name,
                "caller_module": caller_module,
                "caller_path": caller_path,
                "caller_line": caller_line,
                "target": target_name,
                "target_id": incoming_target_id,
                "path": path,
                "line": call_line,
                "source": source,
                "kind": "call",
                "resolved": resolved,
                "confidence": confidence,
            }
            identity = (
                direction,
                path,
                call_line,
                caller_name,
                incoming_target_id,
                source,
            )
            results[identity] = item

    return sorted(
        results.values(),
        key=lambda item: (
            item["path"],
            item["line"],
            item["direction"],
            item["caller"],
            item["target"],
            item["source"],
        ),
    )


def _affected_modules(
    data: dict[str, Any], target_modules: set[str], direct_callers: set[str]
) -> list[dict[str, Any]]:
    graph = build_graph(data)
    nodes = {
        str(node["id"]): node
        for node in graph.get("nodes", [])
        if isinstance(node, dict) and node.get("id") is not None
    }
    reverse_edges: dict[str, set[str]] = defaultdict(set)
    for edge in graph.get("edges", []):
        if not isinstance(edge, dict):
            continue
        source = str(edge.get("source") or "")
        target = str(edge.get("target") or "")
        if source in nodes and target in nodes and source != target:
            reverse_edges[target].add(source)

    distances: dict[str, int] = {}
    queue: deque[tuple[str, int]] = deque(
        (module, 0) for module in sorted(target_modules)
    )
    while queue:
        current, distance = queue.popleft()
        for dependent in sorted(reverse_edges.get(current, ())):
            if dependent in target_modules or dependent in distances:
                continue
            distances[dependent] = distance + 1
            queue.append((dependent, distance + 1))

    result = []
    for module_id in sorted(distances):
        node = nodes[module_id]
        roles = ["直接调用方"] if module_id in direct_callers else []
        if distances[module_id] > 1:
            roles.append("传递依赖")
        result.append(
            {
                "module": module_id,
                "path": str(node.get("path") or ""),
                "roles": roles or ["依赖模块"],
                "distance": distances[module_id],
            }
        )
    return result


def analyze(
    project: str | Path,
    *,
    file_query: str | Path | None = None,
    symbol_query: str | None = None,
    index_path: str | Path | None = None,
) -> dict[str, Any]:
    """Analyze an indexed file or symbol without rescanning the project."""
    if (file_query is None) == (symbol_query is None):
        raise ValueError("必须且只能指定文件查询或符号查询")

    project_path = Path(project).expanduser().resolve()
    atlas_path = (
        Path(index_path).expanduser()
        if index_path is not None
        else project_path / ".atlas"
    )
    _, _, data = _read_atlas_index(atlas_path)
    symbols = _index_symbols(data)
    modules = [module for module in data.get("modules", []) if isinstance(module, dict)]
    references = _references(data)
    module_by_path = {
        _normalize_path(str(module.get("path") or "")): str(module.get("id") or "")
        for module in modules
        if module.get("path")
    }

    if file_query is not None:
        requested = Path(file_query).expanduser()
        if requested.is_absolute():
            try:
                requested = requested.resolve().relative_to(project_path)
            except ValueError as error:
                raise ValueError(f"文件必须位于项目目录中：{file_query}") from error
        target_file = _normalize_path(requested)
        if target_file in {"", ".", ".."} or target_file.startswith("../"):
            raise ValueError(f"无效的项目相对路径：{file_query}")
        target_modules = {
            module_id
            for path, module_id in module_by_path.items()
            if path == target_file and module_id
        }
        if not target_modules:
            raise ValueError(f"索引中未找到文件：{target_file}")
        targets = [
            symbol
            for symbol in symbols
            if _normalize_path(str(symbol.get("path") or "")) == target_file
        ]
        query_type = "file"
        query_value = target_file
        target_label = target_file
    else:
        target_symbol = _find_symbol(symbols, str(symbol_query))
        targets = [target_symbol]
        target_file = _normalize_path(str(target_symbol.get("path") or ""))
        target_modules = {str(target_symbol.get("module") or "")}
        target_modules.discard("")
        query_type = "symbol"
        query_value = str(symbol_query)
        target_label = _symbol_label(target_symbol)

    callers = _direct_callers(targets, symbols, references, module_by_path)
    uncertain_references = _uncertain_references(
        targets, symbols, references, module_by_path, target_modules
    )
    direct_caller_modules = {
        caller["caller_module"]
        for caller in callers
        if caller["caller_module"] and caller["caller_module"] not in target_modules
    }
    affected = _affected_modules(data, target_modules, direct_caller_modules)
    return {
        "project": str(project_path),
        "query": {"type": query_type, "value": query_value},
        "target": target_label,
        "target_file": target_file,
        "targets": [
            {
                "id": str(symbol.get("id") or ""),
                "name": str(symbol.get("name") or ""),
                "qualname": str(symbol.get("qualname") or symbol.get("name") or ""),
                "module": str(symbol.get("module") or ""),
                "path": str(symbol.get("path") or target_file),
                "line": _line(symbol.get("lineno", symbol.get("line"))),
            }
            for symbol in targets
        ],
        "callers": callers,
        "uncertain_references": uncertain_references,
        "has_direct_callers": bool(callers),
        "affected_modules": affected,
    }


def render_text(report: dict[str, Any]) -> str:
    """Render a concise terminal report for an indexed change-impact query."""
    targets = report.get("targets", [])
    callers = report.get("callers", [])
    uncertain = report.get("uncertain_references", [])
    affected = report.get("affected_modules", [])
    lines = [f"变更影响查询：{report.get('target', report.get('target_file', ''))}"]
    if report.get("target_file"):
        lines.append(f"目标文件：{report['target_file']}")
    if targets:
        lines.append(f"目标符号（{len(targets)}）")
        lines.extend(
            f"  {_symbol_label(target)}（{target.get('path', '')}:{target.get('line', 1)}）"
            for target in targets
        )
    lines.append(f"直接调用方（{len(callers)}）")
    if callers:
        lines.extend(
            f"  {caller['caller']}（{caller['path']}:{caller['line']}）"
            for caller in callers
        )
    else:
        lines.append("  暂无已静态解析的直接调用方。")
    lines.append(f"受影响模块（{len(affected)}）")
    if affected:
        lines.extend(
            f"  {module['module']}（{module.get('path') or '路径未知'}；"
            f"{', '.join(module['roles'])}）"
            for module in affected
        )
    else:
        lines.append("  未发现依赖目标模块的下游模块。")
    if uncertain:
        lines.append(f"不确定调用（{len(uncertain)}）")
        lines.extend(
            f"  {'潜在调用方' if item['direction'] == 'incoming' else '目标中的调用'}："
            f"{item['caller']} → {item['target']}（{item['path']}:{item['line']}；"
            f"置信度：{item['confidence']}）"
            for item in uncertain
        )
    return "\n".join(lines) + "\n"


def render_markdown(report: dict[str, Any]) -> str:
    """Render the same change-impact data as a Markdown report."""
    targets = report.get("targets", [])
    callers = report.get("callers", [])
    uncertain = report.get("uncertain_references", [])
    affected = report.get("affected_modules", [])
    lines = [f"# 变更影响：{report.get('target', report.get('target_file', ''))}", ""]
    if report.get("target_file"):
        lines.extend([f"目标文件：`{report['target_file']}`", ""])
    if targets:
        lines.extend([f"## 目标符号（{len(targets)}）"])
        lines.extend(
            f"- `{_symbol_label(target)}`（`{target.get('path', '')}:{target.get('line', 1)}`）"
            for target in targets
        )
        lines.append("")
    lines.append(f"## 直接调用方（{len(callers)}）")
    if callers:
        lines.extend(
            f"- `{caller['caller']}`（`{caller['path']}:{caller['line']}`）"
            for caller in callers
        )
    else:
        lines.append("- 暂无已静态解析的直接调用方。")
    lines.extend(["", f"## 受影响模块（{len(affected)}）"])
    if affected:
        lines.extend(
            f"- `{module['module']}`（`{module.get('path') or '路径未知'}`；"
            f"{', '.join(module['roles'])}）"
            for module in affected
        )
    else:
        lines.append("- 未发现依赖目标模块的下游模块。")
    if uncertain:
        lines.extend(["", f"## 不确定调用（{len(uncertain)}）"])
        lines.extend(
            f"- {'潜在调用方' if item['direction'] == 'incoming' else '目标中的调用'}："
            f"`{item['caller']}` → `{item['target']}`"
            f"（`{item['path']}:{item['line']}`；置信度：`{item['confidence']}`）"
            for item in uncertain
        )
    return "\n".join(lines) + "\n"
