"""Search indexed source symbols and files by partial names."""

from __future__ import annotations

from pathlib import Path
from typing import Any

_TYPE_NAMES = {
    "class": "类",
    "function": "函数",
    "method": "方法",
    "file": "文件",
    "config": "配置项",
    "route": "路由",
    "type": "类型",
}
_TYPE_ALIASES = {
    "类": "class",
    "函数": "function",
    "方法": "method",
    "文件": "file",
    "配置项": "config",
    "路由": "route",
    "类型": "type",
}


def _symbol_type(symbol: dict[str, Any], class_names: set[tuple[str, str]]) -> str:
    kind = str(symbol.get("kind", "symbol"))
    if kind == "function":
        parent = str(symbol.get("qualname", "")).rpartition(".")[0]
        if parent and (str(symbol.get("module", "")), parent) in class_names:
            return "method"
    return kind


def _subsequence_score(query: str, value: str) -> int | None:
    """Return a small gap score when query characters occur in order."""
    positions: list[int] = []
    cursor = 0
    for character in query:
        position = value.find(character, cursor)
        if position < 0:
            return None
        positions.append(position)
        cursor = position + 1
    return positions[-1] - positions[0] + 1 - len(positions)


def _match_score(query: str, candidates: list[str]) -> int | None:
    best: int | None = None
    for candidate in candidates:
        value = candidate.casefold()
        if value == query:
            score = 0
        elif query in value:
            score = 10 + value.index(query)
        else:
            gap = _subsequence_score(query, value)
            if gap is None:
                continue
            score = 100 + gap
        if best is None or score < best:
            best = score
    return best


def search(
    index: dict[str, Any],
    query: str,
    *,
    kind: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Search index symbols and files with case-insensitive partial matching.

    A matching character subsequence is also accepted after exact and contiguous
    matches, which lets readers find names when they only remember key letters.
    ``kind`` accepts ``class``, ``function``, ``method``, ``file`` and their
    Simplified Chinese labels. Results include the full indexed ``source``, or an
    empty string when source is unavailable.
    """
    normalized_query = query.strip().casefold()
    if not normalized_query:
        raise ValueError("搜索词不能为空")
    if limit < 1:
        raise ValueError("结果数量必须大于 0")

    normalized_kind = _TYPE_ALIASES.get(kind or "", kind)
    if normalized_kind is not None and normalized_kind not in _TYPE_NAMES:
        allowed = "、".join([*_TYPE_NAMES, *_TYPE_ALIASES])
        raise ValueError(f"不支持的类型筛选：{kind}（可选：{allowed}）")

    symbols = index.get("symbols", [])
    class_names = {
        (str(symbol.get("module", "")), str(symbol.get("qualname", "")))
        for symbol in symbols
        if symbol.get("kind") == "class"
    }
    matches: list[dict[str, Any]] = []

    for symbol in symbols:
        entry_kind = _symbol_type(symbol, class_names)
        if normalized_kind and entry_kind != normalized_kind:
            continue
        name = str(symbol.get("name", ""))
        qualname = str(symbol.get("qualname", name))
        path = str(symbol.get("path", ""))
        score = _match_score(normalized_query, [name, qualname, path])
        if score is None:
            continue
        matches.append(
            {
                "id": symbol.get("id"),
                "name": name,
                "qualname": qualname,
                "kind": entry_kind,
                "type": _TYPE_NAMES.get(entry_kind, entry_kind),
                "path": path,
                "line": int(symbol.get("lineno") or 1),
                "source": str(symbol.get("source") or ""),
                "score": score,
            }
        )

    if normalized_kind in (None, "file"):
        for module in index.get("modules", []):
            path = str(module.get("path", ""))
            name = Path(path).name
            module_name = str(module.get("name", name))
            score = _match_score(normalized_query, [name, module_name, path])
            if score is None:
                continue
            matches.append(
                {
                    "id": f"file:{path}",
                    "name": name,
                    "qualname": module_name,
                    "kind": "file",
                    "type": _TYPE_NAMES["file"],
                    "path": path,
                    "line": 1,
                    "source": str(module.get("source") or ""),
                    "score": score,
                }
            )

    matches.sort(
        key=lambda item: (item["score"], item["path"], item["line"], item["name"])
    )
    return matches[:limit]


def analyze(
    project: str | Path,
    query: str,
    *,
    kind: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Build the real source index and return matching symbols and files."""
    from codebase_atlas.indexer import index_project

    return {
        "query": query,
        "kind": kind,
        "results": search(index_project(project), query, kind=kind, limit=limit),
    }
