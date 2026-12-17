"""Search indexed source symbols, files, and source text."""

from __future__ import annotations

from fnmatch import fnmatchcase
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
        module = str(symbol.get("module") or symbol.get("path") or "")
        if parent and (module, parent) in class_names:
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


def _indexed_symbols(index: dict[str, Any]) -> list[dict[str, Any]]:
    symbols = index.get("symbols")
    if symbols:
        return list(symbols)
    return [
        {
            "path": module.get("path", ""),
            "module": module.get("id") or module.get("name", ""),
            **symbol,
        }
        for module in index.get("modules", [])
        for symbol in module.get("symbols", [])
    ]


def _matches_path(entry_path: str, pattern: str | None) -> bool:
    if pattern is None:
        return True
    normalized = entry_path.replace("\\", "/")
    if any(character in pattern for character in "*?["):
        patterns = [pattern]
        for candidate in patterns:
            if "**/" in candidate:
                shorter = candidate.replace("**/", "", 1)
                if shorter not in patterns:
                    patterns.append(shorter)
        return any(fnmatchcase(normalized, candidate) for candidate in patterns)
    return pattern == "." or pattern in normalized


def _entry_language(entry: dict[str, Any], modules: dict[str, dict[str, Any]]) -> str:
    path = str(entry.get("path", ""))
    language = entry.get("language") or modules.get(path, {}).get("language")
    if language:
        normalized = str(language).casefold()
        return {"py": "python", "rs": "rust"}.get(normalized, normalized)
    return {
        ".py": "python",
        ".pyi": "python",
        ".pyw": "python",
        ".rs": "rust",
    }.get(Path(path).suffix.casefold(), "unknown")


def _indexed_source_lines(
    modules: list[dict[str, Any]], symbols: list[dict[str, Any]]
) -> dict[str, dict[int, str]]:
    sources: dict[str, dict[int, str]] = {}
    complete_paths: set[str] = set()
    for module in modules:
        source = str(module.get("source") or "")
        if source:
            path = str(module.get("path", ""))
            sources[path] = dict(enumerate(source.splitlines(), start=1))
            complete_paths.add(path)
    for symbol in symbols:
        path = str(symbol.get("path", ""))
        if path in complete_paths:
            continue
        source = str(symbol.get("source") or "")
        if source:
            lines = sources.setdefault(path, {})
            start = int(symbol.get("lineno") or 1)
            for number, text in enumerate(source.splitlines(), start=start):
                lines.setdefault(number, text)
    return sources


def _context_excerpt(lines: dict[int, str], line: int, context: int) -> tuple[str, int]:
    if line not in lines:
        return "", line
    start = line
    end = line
    while start > max(1, line - context) and start - 1 in lines:
        start -= 1
    while end < line + context and end + 1 in lines:
        end += 1
    return "\n".join(lines[number] for number in range(start, end + 1)), start


def _enclosing_symbol(
    symbols: list[dict[str, Any]], line: int
) -> dict[str, Any] | None:
    candidates = []
    for symbol in symbols:
        definition = int(symbol.get("lineno") or 1)
        start = int(symbol.get("start_lineno") or definition)
        end = int(
            symbol.get("end_lineno")
            or definition + len(str(symbol.get("source") or "").splitlines()) - 1
        )
        if start <= line <= max(definition, end):
            candidates.append((end - start, -start, str(symbol.get("id", "")), symbol))
    return (
        min(candidates, key=lambda candidate: candidate[:3])[3] if candidates else None
    )


def search(
    index: dict[str, Any],
    query: str,
    *,
    kind: str | None = None,
    limit: int = 20,
    mode: str = "symbol",
    path: str | Path | None = None,
    language: str | None = None,
    context: int | None = None,
    exact: bool = False,
) -> list[dict[str, Any]]:
    """Search names or literal source text without opening source files.

    The default ``symbol`` mode accepts case-insensitive name/path substrings
    and character subsequences. With ``exact=True``, it instead matches symbol
    IDs, names, qualified names, or module-qualified names exactly. ``text``
    mode finds literal case-insensitive substrings in indexed source, returning
    one result per matching line with its innermost symbol, or the file when
    outside a definition. Legacy indexes without module source fall back to
    their existing symbol source snippets.

    ``path`` accepts a project-relative path fragment or glob. Path, language,
    and kind filters apply before ``limit``. ``context`` is the number of source
    lines on either side of the definition or text match. Omitting it preserves
    full symbol source in symbol mode, and uses two context lines in text mode.
    New options add ``language``, ``symbol`` (qualified name or ``None`` for a
    file), ``snippet``, and ``source_line`` (the excerpt's first real line).
    Calling with only the original options preserves the original result keys.
    """
    raw_query = query.strip()
    normalized_query = raw_query.casefold()
    if not normalized_query:
        raise ValueError("搜索词不能为空")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("结果数量必须大于 0")
    if mode not in {"symbol", "text"}:
        raise ValueError(f"不支持的搜索模式：{mode}（可选：symbol、text）")
    if context is not None and (
        isinstance(context, bool) or not isinstance(context, int) or context < 0
    ):
        raise ValueError("上下文行数必须是大于或等于 0 的整数")

    path_pattern = str(path).strip().replace("\\", "/") if path is not None else None
    if path_pattern == "":
        raise ValueError("路径筛选不能为空")
    if path_pattern is not None:
        while path_pattern.startswith("./"):
            path_pattern = path_pattern[2:]
        path_pattern = path_pattern.rstrip("/") or "."
    normalized_language = language.strip().casefold() if language is not None else None
    normalized_language = {"py": "python", "rs": "rust"}.get(
        normalized_language, normalized_language
    )
    if normalized_language is not None and normalized_language not in {
        "python",
        "rust",
    }:
        raise ValueError(f"不支持的语言筛选：{language}（可选：python、rust）")

    normalized_kind = _TYPE_ALIASES.get(kind or "", kind)
    if normalized_kind is not None and normalized_kind not in _TYPE_NAMES:
        allowed = "、".join([*_TYPE_NAMES, *_TYPE_ALIASES])
        raise ValueError(f"不支持的类型筛选：{kind}（可选：{allowed}）")

    modules = index.get("modules", [])
    modules_by_path = {str(module.get("path", "")): module for module in modules}
    symbols = _indexed_symbols(index)
    class_names = {
        (
            str(symbol.get("module") or symbol.get("path") or ""),
            str(symbol.get("qualname", "")),
        )
        for symbol in symbols
        if symbol.get("kind") == "class"
    }
    matches: list[dict[str, Any]] = []
    source_lines = (
        _indexed_source_lines(modules, symbols)
        if mode == "text" or context is not None
        else {}
    )

    for symbol in symbols if mode == "symbol" else []:
        entry_kind = _symbol_type(symbol, class_names)
        if normalized_kind and entry_kind != normalized_kind:
            continue
        name = str(symbol.get("name", ""))
        qualname = str(symbol.get("qualname", name))
        entry_path = str(symbol.get("path", ""))
        if not _matches_path(entry_path, path_pattern):
            continue
        if (
            normalized_language
            and _entry_language(symbol, modules_by_path) != normalized_language
        ):
            continue
        if exact:
            module = str(symbol.get("module") or "")
            identities = [str(symbol.get("id") or ""), name, qualname]
            if module:
                identities.append(f"{module}.{qualname}")
            score = 0 if raw_query in identities else None
        else:
            score = _match_score(normalized_query, [name, qualname, entry_path])
        if score is None:
            continue
        matches.append(
            {
                "id": symbol.get("id"),
                "name": name,
                "qualname": qualname,
                "kind": entry_kind,
                "type": _TYPE_NAMES.get(entry_kind, entry_kind),
                "path": entry_path,
                "line": int(symbol.get("lineno") or 1),
                "source": str(symbol.get("source") or ""),
                "score": score,
            }
        )

    if mode == "symbol" and normalized_kind in (None, "file"):
        for module in modules:
            entry_path = str(module.get("path", ""))
            if not _matches_path(entry_path, path_pattern):
                continue
            if (
                normalized_language
                and _entry_language(module, modules_by_path) != normalized_language
            ):
                continue
            name = Path(entry_path).name
            module_name = str(module.get("name", name))
            if exact:
                identities = [f"file:{entry_path}", name, module_name, entry_path]
                score = 0 if raw_query in identities else None
            else:
                score = _match_score(normalized_query, [name, module_name, entry_path])
            if score is None:
                continue
            matches.append(
                {
                    "id": f"file:{entry_path}",
                    "name": name,
                    "qualname": module_name,
                    "kind": "file",
                    "type": _TYPE_NAMES["file"],
                    "path": entry_path,
                    "line": 1,
                    "source": str(module.get("source") or ""),
                    "score": score,
                }
            )

    if mode == "text":
        symbols_by_path: dict[str, list[dict[str, Any]]] = {}
        for symbol in symbols:
            symbols_by_path.setdefault(str(symbol.get("path", "")), []).append(symbol)
        for entry_path, lines in source_lines.items():
            if not _matches_path(entry_path, path_pattern):
                continue
            module = modules_by_path.get(entry_path, {"path": entry_path})
            if (
                normalized_language
                and _entry_language(module, modules_by_path) != normalized_language
            ):
                continue
            for line, text in lines.items():
                position = text.casefold().find(normalized_query)
                if position < 0:
                    continue
                symbol = _enclosing_symbol(symbols_by_path.get(entry_path, []), line)
                entry_kind = _symbol_type(symbol, class_names) if symbol else "file"
                if normalized_kind and entry_kind != normalized_kind:
                    continue
                name = str(symbol.get("name", "")) if symbol else Path(entry_path).name
                qualname = (
                    str(symbol.get("qualname", name))
                    if symbol
                    else str(module.get("name", name))
                )
                matches.append(
                    {
                        "id": symbol.get("id") if symbol else f"file:{entry_path}",
                        "name": name,
                        "qualname": qualname,
                        "kind": entry_kind,
                        "type": _TYPE_NAMES.get(entry_kind, entry_kind),
                        "path": entry_path,
                        "line": line,
                        "source": text,
                        "score": 0
                        if text.casefold() == normalized_query
                        else 10 + position,
                    }
                )

    matches.sort(
        key=lambda item: (item["score"], item["path"], item["line"], item["name"])
    )
    results = matches[:limit]
    if mode != "symbol" or any(
        value is not None for value in (path, language, context)
    ):
        for result in results:
            if mode == "text" or context is not None:
                result["source"], result["source_line"] = _context_excerpt(
                    source_lines.get(result["path"], {}),
                    result["line"],
                    context if context is not None else 2,
                )
            else:
                result["source_line"] = result["line"]
            result["snippet"] = result["source"]
            result["symbol"] = result["qualname"] if result["kind"] != "file" else None
            result["language"] = _entry_language(result, modules_by_path)
    return results


def analyze(
    project: str | Path,
    query: str,
    *,
    kind: str | None = None,
    limit: int = 20,
    mode: str = "symbol",
    path: str | Path | None = None,
    language: str | None = None,
    context: int | None = None,
) -> dict[str, Any]:
    """Build the real source index and return matching symbols and files."""
    from codebase_atlas.indexer import index_project

    report = {
        "query": query,
        "kind": kind,
        "results": search(
            index_project(project),
            query,
            kind=kind,
            limit=limit,
            mode=mode,
            path=path,
            language=language,
            context=context,
        ),
    }
    if mode != "symbol":
        report["mode"] = mode
    if path is not None:
        report["path"] = str(path)
    if language is not None:
        report["language"] = language
    if context is not None:
        report["context"] = context
    return report
