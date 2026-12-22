"""Search indexed symbols and optionally show their resolved call sites."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from atlas.symbol_search import search as search_symbols
from codebase_atlas.indexer import _read_atlas_index

_KIND_LABELS = {
    "class": "类",
    "function": "函数",
    "method": "方法",
    "file": "文件",
    "config": "配置项",
    "route": "路由",
    "type": "类型",
}
_LANGUAGE_LABELS = {"python": "Python", "rust": "Rust", "unknown": "未知"}


def _index_for_search(data: dict[str, Any]) -> dict[str, Any]:
    """Return the symbol and module lists, including legacy nested symbols."""
    modules = [module for module in data.get("modules", []) if isinstance(module, dict)]
    symbols = data.get("symbols")
    if not isinstance(symbols, list) or not symbols:
        symbols = [
            {
                "path": module.get("path", ""),
                "module": module.get("id") or module.get("name", ""),
                **symbol,
            }
            for module in modules
            for symbol in module.get("symbols", [])
            if isinstance(symbol, dict)
        ]
    else:
        symbols = [symbol for symbol in symbols if isinstance(symbol, dict)]
    return {"symbols": symbols, "modules": modules}


def _references(data: dict[str, Any]) -> list[dict[str, Any]]:
    references = data.get("references")
    if isinstance(references, list) and references:
        return [reference for reference in references if isinstance(reference, dict)]
    return [
        reference
        for module in data.get("modules", [])
        if isinstance(module, dict) and isinstance(module.get("references"), list)
        for reference in module["references"]
        if isinstance(reference, dict)
    ]


def _symbol_line(symbol: dict[str, Any]) -> int:
    try:
        return int(symbol.get("lineno") or symbol.get("line") or 1)
    except (TypeError, ValueError):
        return 1


def _symbol_language(
    symbol: dict[str, Any], modules_by_path: dict[str, dict[str, Any]]
) -> str:
    path = str(symbol.get("path") or "")
    language = symbol.get("language") or modules_by_path.get(path, {}).get("language")
    if language:
        normalized = str(language).casefold()
        return {"py": "python", "rs": "rust"}.get(normalized, normalized)
    return {
        ".py": "python",
        ".pyi": "python",
        ".pyw": "python",
        ".rs": "rust",
    }.get(Path(path).suffix.casefold(), "unknown")


def _call_sites(
    candidate: dict[str, Any],
    references: list[dict[str, Any]],
    symbols_by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    candidate_id = str(candidate.get("id") or "")
    if not candidate_id:
        return []

    sites: list[dict[str, Any]] = []
    seen: set[tuple[str, int, str, str]] = set()
    for reference in references:
        if (
            reference.get("kind") != "call"
            or reference.get("resolved") is not True
            or reference.get("confidence") != "static"
            or str(reference.get("to") or "") != candidate_id
        ):
            continue

        path = str(reference.get("path") or "")
        try:
            line = int(reference.get("line") or 1)
        except (TypeError, ValueError):
            line = 1
        source = str(reference.get("call_source") or reference.get("source") or "")
        caller_id = str(reference.get("from") or "")
        caller_symbol = symbols_by_id.get(caller_id)
        caller = None
        if caller_symbol is not None:
            caller = {
                "name": str(caller_symbol.get("name") or ""),
                "qualname": str(
                    caller_symbol.get("qualname") or caller_symbol.get("name") or ""
                ),
                "path": str(caller_symbol.get("path") or path),
                "line": _symbol_line(caller_symbol),
            }
        identity = (path, line, source, caller_id)
        if identity in seen:
            continue
        seen.add(identity)
        sites.append(
            {
                "path": path,
                "line": line,
                "source": source,
                "caller": caller,
                "confidence": "static",
            }
        )

    sites.sort(
        key=lambda site: (
            site["path"],
            site["line"],
            (site["caller"] or {}).get("qualname", ""),
            site["source"],
        )
    )
    return sites


def analyze(
    query: str,
    *,
    index_path: str | Path | None = None,
    kind: str | None = None,
    limit: int = 20,
    with_calls: bool = False,
    exact: bool = False,
    path: str | Path | None = None,
) -> dict[str, Any]:
    """Search an Atlas index, optionally matching identities and attaching callers."""
    _, _, data = _read_atlas_index(index_path or Path(".atlas"))
    index = _index_for_search(data)
    search_options = {"kind": kind, "exact": exact, "path": path}
    matches = search_symbols(index, query, limit=limit, **search_options)
    match_count = len(matches)
    if match_count == limit:
        all_match_limit = max(1, len(index["symbols"]) + len(index["modules"]))
        all_matches = search_symbols(
            index, query, limit=all_match_limit, **search_options
        )
        match_count = len(all_matches)
        matches = all_matches[:limit]

    symbols_by_id = {
        str(symbol["id"]): symbol
        for symbol in index["symbols"]
        if symbol.get("id") is not None
    }
    modules_by_path = {
        str(module.get("path") or ""): module for module in index["modules"]
    }
    references = _references(data) if with_calls else []
    results = []
    for match in matches:
        symbol = symbols_by_id.get(str(match.get("id") or ""), {})
        candidate = {
            "id": match.get("id"),
            "name": match["name"],
            "qualname": match["qualname"],
            "kind": match["kind"],
            "module": str(symbol.get("module") or ""),
            "path": match["path"],
            "line": match["line"],
            "language": _symbol_language(symbol, modules_by_path),
            "source": match["source"],
            "calls": [],
        }
        if with_calls:
            candidate["calls"] = _call_sites(candidate, references, symbols_by_id)
        results.append(candidate)

    return {
        "query": query,
        "kind": kind,
        "with_calls": with_calls,
        "call_scope": "static_resolved_direct_calls_only" if with_calls else None,
        "exact": exact,
        "path": str(path) if path is not None else None,
        "match_count": match_count,
        "results": results,
    }


def render_text(report: dict[str, Any]) -> str:
    """Render matching definitions and their optional incoming call sites."""
    results = report.get("results", [])
    if not results:
        return f"没有找到与“{report.get('query', '')}”匹配的符号或文件。\n"

    match_count = report.get("match_count", len(results))
    lines = [f"匹配数量：{match_count}"]
    if match_count > len(results):
        lines[0] += f"（当前显示前 {len(results)} 项）"
    for index, result in enumerate(results):
        if index:
            lines.append("")
        kind_label = _KIND_LABELS.get(result.get("kind"), result.get("kind", "符号"))
        module = str(result.get("module") or "")
        qualname = str(result.get("qualname") or result.get("name") or "")
        display_name = f"{module}.{qualname}" if module else qualname
        line = int(result.get("line") or 1)
        language = _LANGUAGE_LABELS.get(
            str(result.get("language") or "unknown"),
            str(result.get("language") or "未知"),
        )
        lines.append(
            f"{kind_label}  {display_name}  {result.get('path', '')}:{line}  "
            f"[语言：{language}]"
        )
        source = str(result.get("source") or "")
        if source:
            source_lines = source.splitlines()
            excerpt = source_lines[:12]
            width = len(str(line + len(excerpt) - 1))
            lines.extend(
                f"  {number:>{width}} | {source_line}"
                for number, source_line in enumerate(excerpt, start=line)
            )
            if len(source_lines) > len(excerpt):
                lines.append("  …（源码片段已截断）")
        else:
            lines.append("  （索引未包含可显示的源码片段）")

        if report.get("with_calls"):
            calls = result.get("calls") or []
            lines.append(f"  调用位置（{len(calls)}，仅已静态解析的直接调用）")
            for call in calls:
                caller = call.get("caller") or {}
                caller_name = caller.get("qualname") or "模块级代码"
                caller_path = caller.get("path") or call.get("path", "")
                caller_line = caller.get("line")
                caller_location = (
                    f"{caller_path}:{caller_line}" if caller_line else caller_path
                )
                lines.append(
                    f"    {call.get('path', '')}:{call.get('line', 1)}  "
                    f"调用方 {caller_name}（{caller_location}）"
                )
                call_source = str(call.get("source") or "").strip()
                if call_source:
                    lines.append(f"      {call_source}")
            if not calls:
                lines.append("    未发现已静态解析的调用位置。")
    return "\n".join(lines) + "\n"


def render_json(report: dict[str, Any]) -> str:
    """Render a versioned JSON symbol-query report."""
    payload = {"schema": "codebase-atlas.symbol-query.v1", "data": report}
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
