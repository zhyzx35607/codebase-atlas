"""从 Atlas 索引提取、筛选源码注释中的待办标记。"""

from __future__ import annotations

import io
import re
import tokenize
from collections.abc import Iterable
from pathlib import Path
from typing import Any

_DEFAULT_MARKERS = ("TODO", "FIXME", "HACK")
_CONTEXT_LINES = 2
_RAW_STRING_START = re.compile(r"(?:br|cr|r)(?P<hashes>\#*)\"")


def _normalise_markers(markers: Iterable[str] | None) -> list[str]:
    values = _DEFAULT_MARKERS if markers is None else markers
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        marker = str(value).strip()
        if not marker or "\n" in marker or "\r" in marker:
            raise ValueError("待办标记必须是非空单行文本。")
        folded = marker.casefold()
        if folded not in seen:
            result.append(marker)
            seen.add(folded)
    if not result:
        raise ValueError("至少需要一个非空待办标记。")
    return result


def _marker_pattern(markers: list[str]) -> re.Pattern[str]:
    alternatives = sorted(markers, key=len, reverse=True)
    return re.compile(
        r"(?<!\w)(?P<marker>" + "|".join(map(re.escape, alternatives)) + r")(?!\w)",
        re.IGNORECASE,
    )


def _python_comment_lines(source: str) -> dict[int, list[str]]:
    comments: dict[int, list[str]] = {}
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    try:
        for token in tokens:
            if token.type == tokenize.COMMENT:
                comments.setdefault(token.start[0], []).append(token.string)
    except (tokenize.TokenError, IndentationError):
        # 保留语法错误之前已识别到的注释；代码索引也允许展示不完整源码。
        pass
    return comments


def _rust_raw_string_end(source: str, start: int) -> int | None:
    match = _RAW_STRING_START.match(source, start)
    if not match:
        return None
    hashes = match.group("hashes")
    closing = '"' + hashes
    end = source.find(closing, match.end())
    return len(source) if end < 0 else end + len(closing)


def _rust_string_end(source: str, start: int) -> int | None:
    """返回字符串/字符字面量的末尾；生命周期标记不视作字符字面量。"""
    raw_end = _rust_raw_string_end(source, start)
    if raw_end is not None:
        return raw_end

    quote_at = start
    if source.startswith(('b"', 'c"'), start):
        quote_at += 1
    if source[quote_at : quote_at + 1] not in {'"', "'"}:
        return None
    quote = source[quote_at]
    if quote == "'":
        # Rust 的生命周期写法如 'a、'static 没有闭合单引号。
        probe = quote_at + 1
        if probe < len(source) and source[probe] == "\\":
            probe += 2
        else:
            probe += 1
        if probe >= len(source) or source[probe] != "'":
            return None
    index = quote_at + 1
    escaped = False
    while index < len(source):
        character = source[index]
        if character == "\n" and quote == '"':
            return index
        if escaped:
            escaped = False
        elif character == "\\":
            escaped = True
        elif character == quote:
            return index + 1
        index += 1
    return len(source)


def _rust_comment_lines(source: str) -> dict[int, list[str]]:
    """提取 Rust 的行注释和嵌套块注释，跳过字符串内容。"""
    comments: dict[int, list[str]] = {}
    index = 0
    line_number = 1
    length = len(source)
    while index < length:
        if source[index] == "\n":
            line_number += 1
            index += 1
            continue

        if source.startswith("//", index):
            end = source.find("\n", index)
            if end < 0:
                end = length
            comments.setdefault(line_number, []).append(source[index:end])
            index = end
            continue

        if source.startswith("/*", index):
            depth = 1
            comment_line_start = index
            current_line = line_number
            index += 2
            while index < length and depth:
                if source.startswith("/*", index):
                    depth += 1
                    index += 2
                elif source.startswith("*/", index):
                    depth -= 1
                    index += 2
                    if depth == 0:
                        comments.setdefault(current_line, []).append(
                            source[comment_line_start:index]
                        )
                elif source[index] == "\n":
                    comments.setdefault(current_line, []).append(
                        source[comment_line_start:index]
                    )
                    current_line += 1
                    line_number += 1
                    index += 1
                    comment_line_start = index
                else:
                    index += 1
            if depth:
                comments.setdefault(current_line, []).append(
                    source[comment_line_start:index]
                )
            line_number = current_line + source.count("\n", comment_line_start, index)
            continue

        string_end = _rust_string_end(source, index)
        if string_end is not None:
            line_number += source.count("\n", index, string_end)
            index = string_end
            continue

        index += 1
    return comments


def _source_text(path: Path, module: dict[str, Any]) -> str | None:
    source = module.get("source")
    if isinstance(source, str) and source:
        return source
    try:
        contents = path.read_bytes()
        if path.suffix.lower() == ".py":
            encoding, _ = tokenize.detect_encoding(io.BytesIO(contents).readline)
            return contents.decode(encoding)
        return contents.decode("utf-8")
    except (OSError, UnicodeError, SyntaxError):
        return None


def _relative_module_path(root: Path, value: object) -> Path | None:
    relative = Path(str(value))
    if relative.is_absolute() or ".." in relative.parts:
        return None
    if relative.suffix.lower() not in {".py", ".rs"}:
        return None
    path = (root / relative).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        return None
    return path


def scan_todos(
    project: str | Path,
    markers: list[str] | None = None,
    *,
    index: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """复用 Atlas 的模块索引，提取 Python/Rust 注释中的待办标记。"""
    root = Path(project).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"项目目录不存在：{root}")
    if index is None:
        from codebase_atlas.indexer import index_project

        index = index_project(root)

    marker_list = _normalise_markers(markers)
    pattern = _marker_pattern(marker_list)
    modules = index.get("modules", [])
    by_path: dict[str, tuple[Path, dict[str, Any]]] = {}
    for module in modules:
        if not isinstance(module, dict) or not module.get("path"):
            continue
        path = _relative_module_path(root, module["path"])
        if path is not None:
            by_path.setdefault(path.relative_to(root).as_posix(), (path, module))

    items: list[dict[str, Any]] = []
    sources: dict[str, str] = {}
    for relative, (path, module) in sorted(by_path.items()):
        source = _source_text(path, module)
        if source is None:
            continue
        comment_lines = (
            _python_comment_lines(source)
            if path.suffix.lower() == ".py"
            else _rust_comment_lines(source)
        )
        source_lines = source.splitlines()
        found_in_file = False
        for line_number in sorted(comment_lines):
            if line_number < 1 or line_number > len(source_lines):
                continue
            comment_text = " ".join(comment_lines[line_number])
            line = source_lines[line_number - 1]
            seen: set[str] = set()
            for match in pattern.finditer(comment_text):
                marker = match.group("marker").casefold()
                if marker in seen:
                    continue
                seen.add(marker)
                context_start = max(1, line_number - _CONTEXT_LINES)
                context_end = min(len(source_lines), line_number + _CONTEXT_LINES)
                items.append(
                    {
                        "source_path": relative,
                        "lineno": line_number,
                        "marker": next(
                            item for item in marker_list if item.casefold() == marker
                        ),
                        "text": line.strip(),
                        "context": "\n".join(
                            source_lines[context_start - 1 : context_end]
                        ),
                        "context_start": context_start,
                    }
                )
                found_in_file = True
        if found_in_file:
            sources[relative] = source

    return {
        "project": str(index.get("root") or root.name),
        "markers": marker_list,
        "items": items,
        "sources": sources,
    }


def filter_todos(
    report: dict[str, Any],
    tags: list[str] | None = None,
    path: str | None = None,
    keyword: str | None = None,
) -> dict[str, Any]:
    """按标记、文件路径和注释内容筛选已有待办结果。"""
    tag_values = [value.strip().casefold() for value in (tags or []) if value.strip()]
    path_value = (path or "").strip().casefold()
    keyword_value = (keyword or "").strip().casefold()
    items = [
        item
        for item in report.get("items", [])
        if (not tag_values or str(item.get("marker", "")).casefold() in tag_values)
        and (
            not path_value or path_value in str(item.get("source_path", "")).casefold()
        )
        and (not keyword_value or keyword_value in str(item.get("text", "")).casefold())
    ]
    source_paths = {str(item.get("source_path", "")) for item in items}
    result = {
        **report,
        "items": items,
        "sources": {
            source_path: source
            for source_path, source in report.get("sources", {}).items()
            if source_path in source_paths
        },
        "filters": {"tags": tags or [], "path": path, "keyword": keyword},
    }
    return result


__all__ = ["filter_todos", "scan_todos"]
