from __future__ import annotations

import io
import tokenize
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path


@dataclass(frozen=True)
class DuplicateOccurrence:
    path: Path
    start_line: int
    end_line: int
    source: str


@dataclass(frozen=True)
class DuplicateGroup:
    kind: str
    token_count: int
    occurrences: tuple[DuplicateOccurrence, ...]


@dataclass(frozen=True)
class _Token:
    kind: int
    value: str
    start: tuple[int, int]
    end: tuple[int, int]


@dataclass(frozen=True)
class _FileTokens:
    path: Path
    source: str
    lines: tuple[str, ...]
    tokens: tuple[_Token, ...]


_LAYOUT_TOKENS = {
    tokenize.ENDMARKER,
    tokenize.INDENT,
    tokenize.DEDENT,
    tokenize.NEWLINE,
    tokenize.NL,
    tokenize.ENCODING,
}
_SKIP_DIRECTORIES = {
    ".git",
    ".hg",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "venv",
}
_MAX_PAIRWISE_OCCURRENCES = 128


def find_duplicates(
    root: Path,
    min_tokens: int = 30,
    exclude_dirs: Iterable[str] = (),
) -> list[DuplicateGroup]:
    """Find repeated contiguous Python token blocks below ``root``."""
    root = Path(root)
    if not root.is_dir():
        raise ValueError(f"项目目录不存在或不是目录：{root}")
    if min_tokens < 1:
        raise ValueError("最小令牌数必须大于零")
    exclusions = tuple((name,) for name in _SKIP_DIRECTORIES) + tuple(
        _path_parts(value) for value in exclude_dirs
    )
    files = [
        file_tokens
        for path in sorted(root.rglob("*.py"))
        if path.is_file() and not _is_excluded(path.relative_to(root), exclusions)
        if (file_tokens := _read_tokens(path, path.relative_to(root))) is not None
    ]
    token_windows: dict[tuple[tuple[int, str], ...], list[tuple[int, int]]] = (
        defaultdict(list)
    )
    for file_index, file_tokens in enumerate(files):
        tokens = file_tokens.tokens
        for start in range(len(tokens) - min_tokens + 1):
            window = tuple(
                (token.kind, token.value)
                for token in tokens[start : start + min_tokens]
            )
            token_windows[window].append((file_index, start))

    candidates: dict[tuple[tuple[int, str], ...], set[tuple[int, int, int]]] = (
        defaultdict(set)
    )
    for window, positions in token_windows.items():
        if len(positions) < 2:
            continue
        if len(positions) > _MAX_PAIRWISE_OCCURRENCES:
            selected_positions = []
            last_end_by_file: dict[int, int] = {}
            for file_index, start in positions:
                if start >= last_end_by_file.get(file_index, 0):
                    selected_positions.append((file_index, start))
                    last_end_by_file[file_index] = start + min_tokens
            candidates[window].update(
                (file_index, start, start + min_tokens)
                for file_index, start in selected_positions
            )
            continue
        for left_pos, right_pos in combinations(positions, 2):
            left_file, left_start = left_pos
            right_file, right_start = right_pos
            if left_file == right_file and left_start > right_start:
                left_file, right_file = right_file, left_file
                left_start, right_start = right_start, left_start

            left_tokens = files[left_file].tokens
            right_tokens = files[right_file].tokens
            if left_file == right_file and left_start + min_tokens > right_start:
                continue

            before = 0
            while (
                left_start > before
                and right_start > before
                and _same_token(
                    left_tokens[left_start - before - 1],
                    right_tokens[right_start - before - 1],
                )
            ):
                before += 1

            after = min_tokens
            while (
                left_start + after < len(left_tokens)
                and right_start + after < len(right_tokens)
                and _same_token(
                    left_tokens[left_start + after], right_tokens[right_start + after]
                )
            ):
                after += 1

            left_begin = left_start - before
            right_begin = right_start - before
            left_end = left_start + after
            right_end = right_start + after
            if left_file == right_file and left_end > right_begin:
                continue

            sequence = tuple(
                (token.kind, token.value) for token in left_tokens[left_begin:left_end]
            )
            candidates[sequence].add((left_file, left_begin, left_end))
            candidates[sequence].add((right_file, right_begin, right_end))

    groups: list[DuplicateGroup] = []
    for sequence, spans in candidates.items():
        if len(spans) < 2:
            continue
        occurrences = tuple(
            sorted(
                (
                    _occurrence(files[file_index], start, end)
                    for file_index, start, end in spans
                ),
                key=lambda occurrence: (
                    occurrence.path.as_posix(),
                    occurrence.start_line,
                ),
            )
        )
        if len(occurrences) < 2:
            continue
        variants: dict[str, list[DuplicateOccurrence]] = defaultdict(list)
        for occurrence in occurrences:
            variants[occurrence.source].append(occurrence)

        if len(variants) == 1:
            groups.append(
                DuplicateGroup(
                    kind="exact",
                    token_count=len(sequence),
                    occurrences=occurrences,
                )
            )
        else:
            for variant_occurrences in variants.values():
                if len(variant_occurrences) > 1:
                    groups.append(
                        DuplicateGroup(
                            kind="exact",
                            token_count=len(sequence),
                            occurrences=tuple(variant_occurrences),
                        )
                    )
            groups.append(
                DuplicateGroup(
                    kind="whitespace",
                    token_count=len(sequence),
                    occurrences=tuple(
                        variant_occurrences[0]
                        for variant_occurrences in variants.values()
                    ),
                )
            )

    return sorted(
        groups,
        key=lambda group: (
            -group.token_count,
            -len(group.occurrences),
            tuple(
                (item.path.as_posix(), item.start_line) for item in group.occurrences
            ),
        ),
    )


def render_html(groups: Iterable[DuplicateGroup], project_root: Path) -> str:
    """Render a standalone Simplified Chinese report for duplicate groups."""
    from html import escape

    title = f"{Path(project_root).name or '项目'}重复代码报告"
    ordered = sorted(
        groups,
        key=lambda group: (-group.token_count, -len(group.occurrences)),
    )
    rendered_groups = []
    for index, group in enumerate(ordered, start=1):
        label = "完全重复" if group.kind == "exact" else "仅忽略空白后重复"
        cards = []
        for occurrence in group.occurrences:
            location = (
                f"{occurrence.path.as_posix()}：第 {occurrence.start_line}–"
                f"{occurrence.end_line} 行"
            )
            cards.append(
                '<article class="occurrence">'
                f"<h3>{escape(location)}</h3>"
                f"<pre><code>{escape(occurrence.source)}</code></pre>"
                "</article>"
            )
        rendered_groups.append(
            f'<section class="group"><h2>第 {index} 组 · {label}</h2>'
            f"<p>连续匹配 {group.token_count} 个代码令牌，共 {len(group.occurrences)} 处。</p>"
            f'<div class="occurrences">{"".join(cards)}</div></section>'
        )

    body = "".join(rendered_groups)
    if not body:
        body = '<p class="empty">未发现达到最小长度的重复代码。</p>'
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>
:root {{ color-scheme: light; font: 15px/1.55 system-ui, sans-serif; color: #202b35; background: #f3f5f7; }}
body {{ max-width: 1280px; margin: 0 auto; padding: 2rem 1.25rem 4rem; }}
h1 {{ margin: 0 0 .5rem; font-size: 1.8rem; }}
.intro {{ color: #53616c; margin: 0 0 2rem; }}
.group {{ background: #fff; border: 1px solid #d9e0e5; border-radius: 10px; padding: 1.1rem; margin: 1rem 0; }}
.group h2 {{ margin: 0; font-size: 1.2rem; }}
.group > p {{ color: #53616c; margin: .35rem 0 1rem; }}
.occurrences {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 420px), 1fr)); gap: .8rem; }}
.occurrence {{ min-width: 0; border: 1px solid #e1e6ea; border-radius: 7px; overflow: hidden; }}
.occurrence h3 {{ margin: 0; padding: .65rem .8rem; font: 600 .9rem/1.4 ui-monospace, monospace; overflow-wrap: anywhere; background: #f6f8f9; }}
pre {{ margin: 0; padding: .85rem; overflow: auto; background: #fbfcfd; }}
code {{ font: 13px/1.5 ui-monospace, SFMono-Regular, Consolas, monospace; white-space: pre; }}
.empty {{ padding: 1rem; color: #53616c; background: #fff; border-radius: 8px; }}
</style>
</head>
<body>
<h1>{escape(title)}</h1>
<p class="intro">报告按重复代码令牌数从多到少排列。完全重复表示原始代码片段一致，仅忽略空白后重复表示令牌一致、空白格式不同。片段按文件并排展示，可核对路径与行号。</p>
{body}
</body>
</html>
"""


def _read_tokens(path: Path, relative_path: Path) -> _FileTokens | None:
    try:
        with tokenize.open(path) as source_file:
            source = source_file.read()
        tokens = tuple(
            _Token(token.type, token.string, token.start, token.end)
            for token in tokenize.generate_tokens(io.StringIO(source).readline)
            if token.type not in _LAYOUT_TOKENS
        )
    except (OSError, SyntaxError, tokenize.TokenError, IndentationError, UnicodeError):
        return None
    return _FileTokens(
        relative_path, source, tuple(source.splitlines(keepends=True)), tokens
    )


def _same_token(left: _Token, right: _Token) -> bool:
    return left.kind == right.kind and left.value == right.value


def _occurrence(file_tokens: _FileTokens, start: int, end: int) -> DuplicateOccurrence:
    first = file_tokens.tokens[start]
    last = file_tokens.tokens[end - 1]
    start_line, start_column = first.start
    end_line, end_column = last.end
    first_line = file_tokens.lines[start_line - 1]
    if not first_line[:start_column].strip():
        start_column = 0

    if start_line == end_line:
        source = first_line[start_column:end_column]
    else:
        source_parts = [first_line[start_column:]]
        source_parts.extend(file_tokens.lines[start_line : end_line - 1])
        source_parts.append(file_tokens.lines[end_line - 1][:end_column])
        source = "".join(source_parts)
    return DuplicateOccurrence(file_tokens.path, start_line, end_line, source)


def _path_parts(value: str) -> tuple[str, ...]:
    return tuple(
        part for part in value.replace("\\", "/").split("/") if part not in ("", ".")
    )


def _is_excluded(path: Path, exclusions: tuple[tuple[str, ...], ...]) -> bool:
    parts = path.parts
    for excluded in exclusions:
        if not excluded:
            continue
        if len(excluded) == 1 and excluded[0] in parts[:-1]:
            return True
        if any(
            parts[index : index + len(excluded)] == excluded
            for index in range(len(parts))
        ):
            return True
    return False


__all__ = ["DuplicateGroup", "DuplicateOccurrence", "find_duplicates", "render_html"]
