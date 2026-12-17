"""Analyze source files by byte size or physical line count."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from codebase_atlas.indexer import _source_files

from .render import render_html

_SORT_KEYS = {"size": "size_bytes", "lines": "lines"}
_SORT_LABELS = {"size": "文件大小", "lines": "源码行数"}


def analyze(
    project: str | Path, *, sort_by: str = "size", limit: int = 20
) -> dict[str, Any]:
    """Collect and rank indexed source files by size or physical line count."""
    root = Path(project).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"项目目录不存在或不是目录：{root}")
    if sort_by not in _SORT_KEYS:
        raise ValueError("排序方式必须是 size 或 lines")
    if limit < 1:
        raise ValueError("结果数量必须大于 0")

    files = []
    for path in _source_files(root):
        contents = path.read_bytes()
        files.append(
            {
                "path": path.relative_to(root).as_posix(),
                "size_bytes": len(contents),
                "lines": len(contents.splitlines()),
            }
        )

    sort_key = _SORT_KEYS[sort_by]
    tie_breaker = "lines" if sort_by == "size" else "size_bytes"
    files.sort(key=lambda item: (-item[sort_key], -item[tie_breaker], item["path"]))
    return {
        "project": str(root),
        "sort_by": sort_by,
        "sort_label": _SORT_LABELS[sort_by],
        "limit": limit,
        "total_files": len(files),
        "files": files[:limit],
    }


__all__ = ["analyze", "render_html"]
