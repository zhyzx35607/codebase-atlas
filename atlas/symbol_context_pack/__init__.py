"""Build Markdown context packs from an existing Atlas symbol index."""

from __future__ import annotations

import ast
import hashlib
import io
import re
import tokenize
from pathlib import Path
from typing import Any

from atlas.symbol_query import analyze as analyze_symbol_query
from atlas.symbol_usage import analyze as analyze_symbol_usage
from codebase_atlas.indexer import _read_atlas_index


def _import_snippets(
    module: dict[str, Any] | None, source_root: Any, index_directory: Path
) -> tuple[dict[int, str], str | None]:
    if module is None:
        return {}, "索引未包含该引用文件的模块信息。"
    if not isinstance(source_root, str) or not source_root:
        return {}, "索引未包含源码根目录信息。"
    module_path = module.get("path")
    content_hash = module.get("content_hash")
    if not isinstance(module_path, str) or not module_path:
        return {}, "索引未包含有效的模块路径。"
    if not isinstance(content_hash, str) or not content_hash:
        return {}, "索引未包含可校验的源码内容哈希。"
    try:
        relative = Path(module_path)
        if relative.is_absolute() or ".." in relative.parts:
            return {}, "索引中的模块路径不是有效的项目相对路径。"
        root = (index_directory / source_root).resolve()
        source_path = (root / relative).resolve()
        if not source_path.is_relative_to(root):
            return {}, "索引中的模块路径位于源码根目录之外。"
        contents = source_path.read_bytes()
    except (OSError, ValueError, RuntimeError):
        return {}, "无法读取索引对应的源码文件。"
    if hashlib.sha256(contents).hexdigest() != content_hash:
        return {}, "源码内容与索引哈希不一致，请更新索引后重试。"

    try:
        if relative.suffix == ".py":
            encoding, _ = tokenize.detect_encoding(io.BytesIO(contents).readline)
            source = contents.decode(encoding)
            lines = source.splitlines()
            snippets = {
                node.lineno: "\n".join(lines[node.lineno - 1 : node.end_lineno])
                for node in ast.walk(ast.parse(source))
                if isinstance(node, (ast.Import, ast.ImportFrom))
            }
        elif relative.suffix == ".rs":
            source = contents.decode("utf-8")
            lines = source.splitlines()
            snippets = {}
            for match in re.finditer(
                r"(?m)^[ \t]*(?:pub(?:\([^)]*\))?\s+)?use\s+[^;]+;", source
            ):
                start = source.count("\n", 0, match.start()) + 1
                end = source.count("\n", 0, match.end()) + 1
                snippets[start] = "\n".join(lines[start - 1 : end])
                while start > 1 and not lines[start - 2].strip():
                    start -= 1
                    snippets[start] = "\n".join(lines[start - 1 : end])
        else:
            return {}, "索引中的模块不是支持的 Python 或 Rust 源码文件。"
    except (SyntaxError, UnicodeError, LookupError, ValueError):
        return {}, "无法从已校验的源码中提取导入语句。"
    return snippets, None


def _reference_key(reference: dict[str, Any]) -> tuple[str, ...]:
    return tuple(
        str(reference.get(field) or (1 if field == "line" else ""))
        for field in ("path", "line", "kind", "target")
    )


def analyze(
    symbol: str,
    *,
    index_path: str | Path,
    path: str | Path | None = None,
    line: int | None = None,
) -> dict[str, Any]:
    """Collect one symbol definition and its indexed references."""
    try:
        _, index_directory, data = _read_atlas_index(index_path)
        report = analyze_symbol_query(
            symbol,
            index_path=index_path,
            exact=True,
            with_calls=True,
            limit=1_000_000,
            path=path,
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        raise ValueError(f"无法读取 Atlas 索引：{error}") from error
    results = [
        result
        for result in report["results"]
        if result.get("kind") in {"function", "method", "class", "type"}
    ]
    if line is not None:
        results = [result for result in results if result.get("line") == line]

    if not results:
        return {
            "query": symbol,
            "status": "not_found",
            "path": str(path) if path is not None else None,
            "line": line,
            "candidates": [],
        }

    candidates = [
        {
            "id": result.get("id"),
            "name": result.get("name"),
            "qualname": result.get("qualname"),
            "kind": result.get("kind"),
            "path": result.get("path"),
            "line": result.get("line"),
        }
        for result in results
    ]
    if len(results) > 1:
        return {
            "query": symbol,
            "status": "ambiguous",
            "path": str(path) if path is not None else None,
            "line": line,
            "candidates": candidates,
        }

    definition = results[0]
    try:
        usage_report = analyze_symbol_usage(
            str(definition["id"]), index_path=index_path
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        raise ValueError(f"无法读取 Atlas 索引：{error}") from error
    references = usage_report["usages"]
    modules = {
        module["path"]: module
        for module in data["modules"]
        if isinstance(module, dict) and isinstance(module.get("path"), str)
    }
    indexed_sources = {
        _reference_key(reference): str(
            reference.get("call_source") or reference.get("source") or ""
        )
        for container in [data, *modules.values()]
        for field in ("references", "symbol_references")
        if isinstance(container.get(field), list)
        for reference in container[field]
        if isinstance(reference, dict)
        and (reference.get("call_source") or reference.get("source"))
    }
    indexed_symbols = {
        str(indexed_symbol["id"]): indexed_symbol
        for container in [data, *modules.values()]
        if isinstance(container.get("symbols"), list)
        for indexed_symbol in container["symbols"]
        if isinstance(indexed_symbol, dict) and indexed_symbol.get("id") is not None
    }
    import_sources: dict[str, tuple[dict[int, str], str | None]] = {}
    calls_by_location = {
        (call.get("path"), call.get("line")): call
        for call in definition.get("calls", [])
    }
    for reference in references:
        if reference.get("kind") == "import":
            reference_path = str(reference.get("path") or "")
            if reference_path not in import_sources:
                import_sources[reference_path] = _import_snippets(
                    modules.get(reference_path),
                    data.get("source_root"),
                    index_directory,
                )
            snippets, unavailable = import_sources[reference_path]
            reference["source"] = snippets.get(int(reference.get("line") or 1), "")
            if not reference["source"]:
                reference["source_unavailable"] = (
                    unavailable or "索引行号未对应到可验证的导入源码。"
                )
            continue
        reference["source"] = indexed_sources.get(_reference_key(reference), "")
        call = calls_by_location.get((reference.get("path"), reference.get("line")))
        if not reference.get("source") and call:
            reference["source"] = call.get("source", "")
        owner = indexed_symbols.get(str((reference.get("from") or {}).get("id")))
        if owner and isinstance(owner.get("source"), str):
            try:
                offset = int(reference.get("line") or 1) - int(
                    owner.get("lineno") or owner.get("line") or 1
                )
            except (TypeError, ValueError):
                continue
            owner_lines = owner["source"].splitlines()
            if 0 <= offset < len(owner_lines):
                length = max(1, len(reference["source"].splitlines()))
                reference["source"] = "\n".join(owner_lines[offset : offset + length])

    return {
        "query": symbol,
        "status": "ok",
        "definition": definition,
        "references": references,
        "unresolved_count": sum(not item.get("resolved") for item in references),
        "coverage_note": (
            "本包仅展示索引中可识别的定义和直接引用；动态、反射或其他未覆盖的"
            "代码位置可能未被索引，因此未列出不代表仓库中不存在引用。"
        ),
    }


def _code_fence(source: str) -> str:
    longest = max(
        (len(match.group()) for match in re.finditer(r"`+", source)), default=0
    )
    return "`" * max(3, longest + 1)


def _numbered_source(source: str, start_line: int) -> str:
    return "\n".join(
        f"{line_number} | {line}"
        for line_number, line in enumerate(source.splitlines(), start=start_line)
    )


def _code_block(source: str, start_line: int) -> list[str]:
    if not source.strip():
        return ["（索引未包含可显示的源码片段。）"]
    fence = _code_fence(source)
    return [fence, _numbered_source(source.rstrip(), start_line), fence]


def render_markdown(report: dict[str, Any]) -> str:
    """Render a symbol context report, ambiguity, or no-match hint."""
    query = str(report.get("query", ""))
    status = report.get("status")
    if status == "not_found":
        return (
            f"# 符号上下文包：`{query}`\n\n"
            f"未找到符号定义：`{query}`。请确认名称与索引是否正确。\n"
        )

    if status == "ambiguous":
        lines = [
            f"# 符号上下文包：`{query}`",
            "",
            "发现多个同名定义，请使用 `--path` 按项目相对路径选择；",
            "若同一文件内仍有多个候选，可再使用 `--line` 指定定义行号。",
            "",
            "## 候选定义",
        ]
        for candidate in report.get("candidates", []):
            lines.append(
                f"- `{candidate.get('qualname')}`（{candidate.get('kind')}）："
                f"`{candidate.get('path')}:{candidate.get('line')}`"
            )
        return "\n".join(lines) + "\n"

    definition = report["definition"]
    name = str(definition.get("qualname") or definition.get("name") or query)
    source = str(definition.get("source") or "")
    definition_line = int(definition.get("line") or 1)
    path = str(definition.get("path") or "")
    references = report.get("references", [])
    unresolved = [item for item in references if not item.get("resolved")]
    lines = [
        f"# 符号上下文包：`{name}`",
        "",
        f"- 类型：{definition.get('kind')}",
        f"- 定义：`{path}:{definition_line}`",
        "",
        "## 定义",
        "",
        *_code_block(source, definition_line),
        "",
        f"## 直接引用位置（{len(references)} 条）",
        "",
    ]
    if not references:
        lines.append("索引中未收录可确认的直接引用位置。")
    for reference in references:
        status_label = (
            "已解析"
            if reference.get("resolved")
            else "未解析（仅名称匹配，未确认指向此定义）"
        )
        location = f"{reference.get('path', '')}:{reference.get('line', 1)}"
        owner = reference.get("from") or {}
        owner_name = owner.get("qualname") or owner.get("name")
        details = [str(reference.get("kind", "引用")), status_label]
        if owner_name:
            details.append(f"引用方：{owner_name}")
        details.append(f"置信度：{reference.get('confidence', '未知')}")
        unavailable = reference.get("source_unavailable")
        snippet = (
            [f"（源码片段不可用：{unavailable}）"]
            if unavailable
            else _code_block(
                str(reference.get("source") or ""),
                int(reference.get("line") or 1),
            )
        )
        lines.extend(
            [
                f"### `{location}`",
                "",
                f"- {'；'.join(details)}",
                "",
                *snippet,
                "",
            ]
        )

    lines.extend(
        [
            f"## 未解析引用（{len(unresolved)} 条）",
            "",
        ]
    )
    if unresolved:
        for reference in unresolved:
            lines.append(
                f"- `{reference.get('path', '')}:{reference.get('line', 1)}`"
                f"（{reference.get('kind', '引用')}，置信度："
                f"{reference.get('confidence', '未知')}）"
            )
    else:
        lines.append("索引中未发现与该符号名称匹配的未解析引用。")
    lines.extend(["", f"> {report['coverage_note']}", ""])
    return "\n".join(lines)
