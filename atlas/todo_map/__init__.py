"""扫描源码中的 TODO 类待办标记。"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from codebase_atlas.indexer import SKIP_DIRECTORIES

_SOURCE_EXTENSIONS = {
    ".c",
    ".cc",
    ".cpp",
    ".cs",
    ".css",
    ".go",
    ".h",
    ".hpp",
    ".html",
    ".java",
    ".js",
    ".jsx",
    ".kt",
    ".kts",
    ".php",
    ".py",
    ".pyi",
    ".rb",
    ".rs",
    ".sh",
    ".sql",
    ".swift",
    ".ts",
    ".tsx",
}


def _marker_pattern(markers: list[str]) -> tuple[re.Pattern[str], dict[str, str]]:
    by_lower = {marker.casefold(): marker for marker in markers}
    alternatives = sorted(markers, key=len, reverse=True)
    pattern = re.compile(
        r"(?<!\w)(?P<marker>" + "|".join(map(re.escape, alternatives)) + r")(?!\w)",
        re.IGNORECASE,
    )
    return pattern, by_lower


def scan_todos(project: str | Path, markers: list[str] | None = None) -> dict[str, Any]:
    """扫描常见源码文件中的标记，不导入或执行项目代码。"""
    root = Path(project).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"项目目录不存在：{root}")

    marker_list = markers or ["TODO", "FIXME"]
    marker_list = list(dict.fromkeys(marker.strip() for marker in marker_list))
    if not marker_list or any(not marker for marker in marker_list):
        raise ValueError("至少需要一个非空标记词。")
    if any("\n" in marker or "\r" in marker for marker in marker_list):
        raise ValueError("标记词不能包含换行符。")
    pattern, by_lower = _marker_pattern(marker_list)

    files: list[Path] = []
    for directory, subdirectories, filenames in os.walk(root):
        subdirectories[:] = sorted(
            name for name in subdirectories if name not in SKIP_DIRECTORIES
        )
        files.extend(
            Path(directory, name)
            for name in filenames
            if Path(name).suffix.lower() in _SOURCE_EXTENSIONS
        )
    files.sort()
    items: list[dict[str, Any]] = []
    sources: dict[str, str] = {}
    for path in files:
        relative = path.relative_to(root).as_posix()
        try:
            source = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            continue
        found: list[dict[str, Any]] = []
        for line_number, line in enumerate(source.splitlines(), start=1):
            seen: set[str] = set()
            for match in pattern.finditer(line):
                marker = by_lower[match.group("marker").casefold()]
                if marker.casefold() in seen:
                    continue
                seen.add(marker.casefold())
                found.append(
                    {
                        "source_path": relative,
                        "lineno": line_number,
                        "marker": marker,
                        "text": line.strip(),
                    }
                )
        if found:
            items.extend(found)
            sources[relative] = source

    return {
        "project": root.name,
        "markers": marker_list,
        "items": items,
        "sources": sources,
    }


__all__ = ["scan_todos"]
