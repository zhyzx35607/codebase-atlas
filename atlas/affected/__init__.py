"""Query files and symbols recorded by the latest Atlas index update.

The affected query deliberately reads the persisted index snapshot.  It does
not rescan the project or ask Git for a new status, which keeps the result tied
to the incremental update that produced the snapshot.
"""

from __future__ import annotations

import json
import posixpath
from collections.abc import Iterable
from pathlib import Path
from typing import Any

_PATH_KEYS = ("path", "file", "relative_path", "filename", "name")
_STATUS_KEYS = ("status", "change_status", "change", "state")


def _index_path(atlas: str | Path | None, project: Path) -> Path:
    """Resolve an Atlas directory or an ``index.json`` path."""
    candidate = Path(atlas).expanduser() if atlas is not None else project / ".atlas"
    if candidate.is_dir():
        candidate = candidate / "index.json"
    return candidate.resolve()


def _normalise_path(value: object, project: Path | None = None) -> str | None:
    """Return a stable project-relative POSIX path for an index value."""
    if value is None:
        return None
    text = str(value).strip().replace("\\", "/")
    if not text:
        return None

    # Git and the index normally contain relative paths.  Accept absolute
    # paths too, since callers sometimes construct a synthetic index by hand.
    path = Path(text)
    if project is not None and path.is_absolute():
        try:
            text = path.resolve().relative_to(project.resolve()).as_posix()
        except ValueError:
            text = path.as_posix()

    # ``normpath`` also removes a leading ``./`` while retaining a useful
    # representation for paths containing spaces or non-ASCII characters.
    text = posixpath.normpath(text)
    if text == ".":
        return None
    return text.lstrip("/")


def _record_path(item: object) -> str | None:
    if isinstance(item, str):
        return item
    if not isinstance(item, dict):
        return None
    for key in _PATH_KEYS:
        value = item.get(key)
        if value is not None and str(value).strip():
            return str(value)
    return None


def _record_status(item: object) -> tuple[object | None, bool]:
    """Return a status and whether it was explicitly supplied."""
    if not isinstance(item, dict):
        return None, False
    for key in _STATUS_KEYS:
        value = item.get(key)
        if value is not None and str(value).strip():
            return value, True
    return None, False


def _iter_items(value: object) -> Iterable[object]:
    if isinstance(value, (list, tuple, set)):
        return value
    if isinstance(value, dict):
        # A single file record is common for failed/deleted entries.  A map of
        # path to status is also accepted for hand-written indexes.
        if _record_path(value) is not None:
            return (value,)
        return tuple({"path": path, "status": status} for path, status in value.items())
    if value is None or isinstance(value, (str, bytes)):
        return () if value is None or isinstance(value, bytes) else (value,)
    return ()


def _error_text(item: object) -> str | None:
    if not isinstance(item, dict):
        return None
    for key in ("error", "message", "reason", "detail"):
        value = item.get(key)
        if value is not None and str(value).strip():
            return str(value)
    return None


def _collect_changes(
    data: dict[str, Any], project: Path
) -> tuple[list[dict[str, Any]], list[str]]:
    """Merge change summaries from old and new index layouts.

    Older indexes expose Git's ``changed_files`` records.  Incremental
    indexes may additionally expose path-only lists and a separate
    ``git_changed_files`` field.  Path-only entries receive ``M`` as a
    conservative status, while explicit statuses are retained verbatim.
    """
    merged: dict[str, dict[str, Any]] = {}
    explicit_status: set[str] = set()
    failed: dict[str, str | None] = {}

    def add_change(item: object, default_status: object = "M") -> None:
        raw_path = _record_path(item)
        path = _normalise_path(raw_path, project)
        if path is None:
            return
        status, supplied = _record_status(item)
        if status is None:
            status = default_status
        record = {"path": path, "status": status}
        if isinstance(item, dict):
            # Keep only a small, useful subset of metadata.  The public report
            # remains stable when the incremental writer adds diagnostics.
            for key in ("added", "removed", "error", "message"):
                if key in item:
                    record[key] = item[key]
        previous = merged.get(path)
        if previous is None or supplied or path not in explicit_status:
            merged[path] = record
        if supplied:
            explicit_status.add(path)

    def add_failed(item: object) -> None:
        raw_path = _record_path(item)
        path = _normalise_path(raw_path, project)
        if path is None:
            return
        failed[path] = _error_text(item)
        # Failed files are part of the affected set even when the incremental
        # writer omitted them from changed_files.  There are no current
        # symbols for a newly failed file, while an existing record remains
        # available for callers to inspect.
        if path not in merged:
            add_change(item, "failed")

    # A persisted incremental summary describes the update that produced this
    # snapshot.  Prefer its detailed records over Git's workspace status,
    # which can include generated files such as ``.atlas/index.json``.  This
    # keeps ``affected`` tied to the source files actually examined by the
    # updater.  Older full-scan indexes do not have the summary and continue
    # to use the historical Git ``changed_files`` records below.
    incremental = data.get("incremental")
    if isinstance(incremental, dict):
        add_sources: list[tuple[object, object]] = [
            (incremental.get("changed_file_details"), "M"),
            (data.get("changed_file_details"), "M"),
            (incremental.get("changed_files"), "M"),
            (data.get("changed_files"), "M"),
            (incremental.get("deleted_files"), "D"),
            (data.get("deleted_files"), "D"),
        ]
        for item in _iter_items(incremental.get("failed")):
            add_failed(item)
        for item in _iter_items(incremental.get("failed_files")):
            add_failed(item)
    else:
        add_sources = [
            (data.get("changed_files"), "M"),
            (data.get("git_changed_files"), "M"),
        ]

    for value, default_status in add_sources:
        for item in _iter_items(value):
            add_change(item, default_status)
    for item in _iter_items(data.get("failed")):
        add_failed(item)
    for item in _iter_items(data.get("failed_files")):
        add_failed(item)

    records = sorted(merged.values(), key=lambda item: item["path"])
    failed_paths = sorted(failed)
    return records, failed_paths


def _load_index(
    project: Path,
    atlas: str | Path | None,
    index: dict[str, Any] | None,
) -> tuple[dict[str, Any], Path | None]:
    if index is not None:
        if not isinstance(index, dict):
            raise TypeError("index must be a mapping")
        path = None if atlas is None else _index_path(atlas, project)
        return index, path

    path = _index_path(atlas, project)
    if not path.is_file():
        raise ValueError(f"Atlas index not found: {path}")
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Unable to read Atlas index: {path}") from error
    if not isinstance(loaded, dict):
        raise TypeError(f"Atlas index must contain an object: {path}")
    return loaded, path


def analyze(
    project: str | Path,
    *,
    atlas: str | Path | None = None,
    index: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return changed files and symbols defined in those files.

    ``atlas`` may point to the scan output directory or directly to
    ``index.json``.  Supplying ``index`` is useful to API callers that already
    loaded the snapshot and avoids a second disk read.
    """
    project_path = Path(project).expanduser()
    if project_path.exists() and not project_path.is_dir():
        raise ValueError(f"project directory does not exist: {project_path}")
    project_path = project_path.resolve()
    data, index_path = _load_index(project_path, atlas, index)

    changed_files, failed_files = _collect_changes(data, project_path)
    changed_by_path = {item["path"]: item["status"] for item in changed_files}
    symbols: list[dict[str, Any]] = []
    for source in data.get("symbols", []):
        if not isinstance(source, dict):
            continue
        path = _normalise_path(source.get("path"), project_path)
        if path is None or path not in changed_by_path:
            continue
        line = source.get("lineno", source.get("line", source.get("start_lineno")))
        record: dict[str, Any] = {
            "id": source.get("id"),
            "name": source.get("name"),
            "qualname": source.get("qualname", source.get("name")),
            "kind": source.get("kind"),
            "module": source.get("module"),
            "path": path,
            "lineno": line,
            "change_status": changed_by_path[path],
        }
        symbols.append(record)
    symbols.sort(
        key=lambda item: (
            item["path"],
            item["lineno"] if isinstance(item["lineno"], int) else 0,
            str(item.get("qualname") or ""),
            str(item.get("kind") or ""),
            str(item.get("id") or ""),
        )
    )

    report: dict[str, Any] = {
        "project": str(project_path),
        "atlas": str(index_path) if index_path is not None else None,
        "changed_files": changed_files,
        "symbols": symbols,
        "failed_files": failed_files,
    }
    return report


def render_text(report: dict[str, Any]) -> str:
    """Render a concise terminal summary."""
    lines = [
        f"项目：{report.get('project', '')}",
        f"变更文件（{len(report.get('changed_files', []))}）",
    ]
    changed_files = report.get("changed_files", [])
    if changed_files:
        lines.extend(
            f"  {item.get('status', 'M')} {item.get('path', '')}"
            for item in changed_files
        )
    else:
        lines.append("  无")

    symbols = report.get("symbols", [])
    lines.append(f"受影响符号（{len(symbols)}）")
    if symbols:
        for symbol in symbols:
            path = symbol.get("path", "")
            line = symbol.get("lineno", symbol.get("line", "?"))
            qualname = symbol.get("qualname") or symbol.get("name") or "<anonymous>"
            kind = symbol.get("kind") or "symbol"
            lines.append(f"  {path}:{line} {qualname} [{kind}]")
    else:
        lines.append("  无")

    failed = report.get("failed_files", [])
    if failed:
        lines.append(f"解析失败（{len(failed)}）")
        lines.extend(f"  {path}" for path in failed)
    return "\n".join(lines) + "\n"


def render_json(report: dict[str, Any]) -> str:
    """Render the report as UTF-8 friendly JSON."""
    return json.dumps(report, ensure_ascii=False, indent=2) + "\n"


render_terminal = render_text

__all__ = ["analyze", "render_json", "render_terminal", "render_text"]
