"""Read-only review maps for tracked Git changes and Python call sites."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Any

from atlas.change_impact import (
    _HUNK,
    _file_symbol,
    _index_maps,
    _index_revision,
    _normalize_file,
)
from atlas.change_impact import _callers as _impact_callers
from codebase_atlas import indexer
from codebase_atlas.review_risk import (
    _resolve_revision,
    _specific_symbols,
    _symbol_key,
)

_SCHEMA = "codebase-atlas.change-review-map.v1"
_STATIC_LIMITATION = (
    "静态分析只能识别可解析源码中的定义和直接调用，可能遗漏动态调用、反射、"
    "依赖注入及其他运行时影响。"
)


def _git(
    repo: Path, *arguments: str, check: bool = True
) -> subprocess.CompletedProcess[bytes]:
    result = subprocess.run(
        [
            "git",
            "--literal-pathspecs",
            "--no-optional-locks",
            "-C",
            str(repo),
            *arguments,
        ],
        capture_output=True,
        check=False,
    )
    if check and result.returncode:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(message or f"git {' '.join(arguments)} 执行失败")
    return result


def _repository_root(path: Path) -> Path:
    result = _git(path, "rev-parse", "--show-toplevel")
    return Path(os.fsdecode(result.stdout).strip()).resolve()


def _changed_paths(repo: Path, base_revision: str) -> list[dict[str, str]]:
    result = _git(
        repo,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--name-status",
        "-z",
        base_revision,
        "--",
    )
    fields = result.stdout.decode("utf-8", errors="surrogateescape").split("\0")
    changed: list[dict[str, str]] = []
    cursor = 0
    while cursor < len(fields) and fields[cursor]:
        status, path = fields[cursor], fields[cursor + 1]
        changed.append({"status": status[0], "path": path})
        cursor += 2
    return sorted(changed, key=lambda item: item["path"])


def _line_changes(
    repo: Path, base_revision: str, path: str
) -> tuple[
    list[tuple[int, int]], list[tuple[int, int]], int, int, list[dict[str, Any]]
]:
    result = _git(
        repo,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--unified=0",
        base_revision,
        "--",
        path,
    )
    added_ranges: list[tuple[int, int]] = []
    deleted_ranges: list[tuple[int, int]] = []
    added_count = deleted_count = 0
    changes: list[dict[str, Any]] = []
    old_line = new_line = 0
    in_hunk = False
    for raw_line in result.stdout.decode("utf-8", errors="replace").splitlines():
        match = _HUNK.match(raw_line)
        if match:
            old_start, old_count, new_start, new_count = match.groups()
            old_count = int(old_count or "1")
            new_count = int(new_count or "1")
            old_line = int(old_start) - (1 if old_count else 0)
            new_line = int(new_start) - (1 if new_count else 0)
            in_hunk = True
            continue
        if not in_hunk or not raw_line or raw_line.startswith("\\"):
            continue
        if raw_line.startswith("-"):
            old_line += 1
            deleted_ranges.append((old_line, old_line))
            deleted_count += 1
            changes.append(
                {"change": "deleted", "line": old_line, "content": raw_line[1:]}
            )
        elif raw_line.startswith("+"):
            new_line += 1
            added_ranges.append((new_line, new_line))
            added_count += 1
            changes.append(
                {"change": "added", "line": new_line, "content": raw_line[1:]}
            )
        elif raw_line.startswith(" "):
            old_line += 1
            new_line += 1
    return added_ranges, deleted_ranges, added_count, deleted_count, changes


def _snapshot_worktree(repo: Path, destination: Path) -> None:
    """Copy only indexed source files, so untracked files cannot affect analysis."""
    output = _git(repo, "ls-files", "--cached", "-z", "--")
    paths = output.stdout.decode("utf-8", errors="surrogateescape").split("\0")
    for path in sorted({item for item in paths if item}):
        relative = PurePosixPath(path)
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or relative.suffix not in {".py", ".rs"}
            or any(part in indexer.SKIP_DIRECTORIES for part in relative.parts)
            or any(
                repo.joinpath(*relative.parts[:index]).is_symlink()
                for index in range(1, len(relative.parts))
            )
        ):
            continue
        source = repo.joinpath(*relative.parts)
        if source.is_symlink() or not source.is_file():
            continue
        target = destination.joinpath(*relative.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())


def _index_worktree(repo: Path, directory: Path) -> dict[str, Any]:
    source = directory / repo.name
    source.mkdir(parents=True)
    _snapshot_worktree(repo, source)
    return indexer.index_project(source)


def _symbol_record(
    symbol: dict[str, Any], change: str, snapshot: str
) -> dict[str, Any]:
    return {**_file_symbol(symbol, change), "snapshot": snapshot}


def _symbol_evidence(
    module: dict[str, Any] | None,
    line: int,
    snapshot: str,
    changes: dict[tuple[str, str, str], tuple[dict[str, Any], str, str]],
) -> list[dict[str, Any]]:
    if module is None or module.get("error"):
        return []
    matches = _specific_symbols(module["symbols"], [(line, line)])
    records = []
    for symbol in matches:
        event = changes.get(_symbol_key(symbol))
        change = event[1] if event else "modified"
        records.append(_symbol_record(symbol, change, snapshot))
    return records


def _callers(
    symbol: dict[str, Any], data: dict[str, Any], snapshot: str
) -> list[dict[str, Any]]:
    callers = _impact_callers(symbol, data)
    modules = {module["path"]: module["name"] for module in data["modules"]}
    for caller in callers:
        caller["snapshot"] = snapshot
        if caller["qualname"] == "<module>":
            caller["module"] = modules.get(caller["path"], caller["module"])
    return callers


def _unsupported_reason(
    path: str,
    base_module: dict[str, Any] | None,
    worktree_module: dict[str, Any] | None,
) -> str | None:
    if Path(path).suffix != ".py":
        return "仅支持 Python 源码的符号与调用关系分析。"
    for label, module in (("基准版本", base_module), ("当前工作区", worktree_module)):
        if module and module.get("error"):
            return f"{label}的 Python 解析失败：{module['error']}"
    if base_module is None and worktree_module is None:
        return "该 Python 文件未进入静态索引，无法定位符号。"
    return None


def analyze(
    repo: str | Path,
    *,
    base: str = "HEAD",
    files: Iterable[str | Path] | None = None,
) -> dict[str, Any]:
    """Compare a Git base revision with the tracked working tree."""
    requested_repo = Path(repo).expanduser().resolve()
    if not requested_repo.is_dir():
        raise ValueError(f"仓库目录不存在：{requested_repo}")
    project = _repository_root(requested_repo)
    base_revision = _resolve_revision(project, base)
    changed = _changed_paths(project, base_revision)
    if files:
        requested = {_normalize_file(project, value) for value in files}
        changed_paths = {item["path"] for item in changed}
        missing = sorted(requested - changed_paths)
        if missing:
            raise ValueError("指定文件没有出现在本次 Git 差异中：" + "、".join(missing))
        changed = [item for item in changed if item["path"] in requested]

    with tempfile.TemporaryDirectory(
        prefix="atlas-change-review-map-", dir=os.environ.get("TMPDIR") or None
    ) as temporary:
        work = Path(temporary)
        base_data = _index_revision(project, base_revision, work / "base")
        worktree_data = _index_worktree(project, work / "worktree")

    base_symbols, base_modules = _index_maps(base_data)
    worktree_symbols, worktree_modules = _index_maps(worktree_data)
    file_records: list[dict[str, Any]] = []
    impacts: dict[
        tuple[str, str, str], tuple[dict[str, Any], str, dict[str, Any], str]
    ] = {}
    limitations = [_STATIC_LIMITATION]

    for item in changed:
        path = item["path"]
        base_module = base_modules.get(path)
        worktree_module = worktree_modules.get(path)
        added_ranges, deleted_ranges, added_count, deleted_count, line_records = (
            _line_changes(project, base_revision, path)
        )
        reason = _unsupported_reason(path, base_module, worktree_module)
        supported = reason is None
        touched: dict[tuple[str, str, str], tuple[dict[str, Any], str, str]] = {}

        if supported:
            for old_symbol in _specific_symbols(
                base_module["symbols"] if base_module else [], deleted_ranges
            ):
                key = _symbol_key(old_symbol)
                current = worktree_symbols.get(key)
                if current:
                    event = (current, "modified", "working-tree")
                else:
                    event = (old_symbol, "deleted", "base")
                touched[key] = event
                impacts[key] = (
                    event[0],
                    event[1],
                    worktree_data if current else base_data,
                    event[2],
                )

            for current in _specific_symbols(
                worktree_module["symbols"] if worktree_module else [], added_ranges
            ):
                key = _symbol_key(current)
                old = base_symbols.get(key)
                event = (
                    current,
                    "modified" if old else "added",
                    "working-tree",
                )
                touched[key] = event
                impacts[key] = (event[0], event[1], worktree_data, event[2])

            if not touched and (added_ranges or deleted_ranges):
                module = worktree_module or base_module
                if module:
                    snapshot = "working-tree" if worktree_module else "base"
                    change = (
                        "modified"
                        if worktree_module and base_module
                        else "added"
                        if worktree_module
                        else "deleted"
                    )
                    line = 1
                    synthetic = {
                        "id": f"{module['id']}:<module>",
                        "name": module["name"],
                        "qualname": "<module>",
                        "kind": "module",
                        "module": module["name"],
                        "path": path,
                        "lineno": line,
                        "end_lineno": line,
                        "source": "",
                    }
                    key = (module["name"], "<module>", "module")
                    event = (synthetic, change, snapshot)
                    touched[key] = event
                    impacts[key] = (
                        synthetic,
                        change,
                        worktree_data if worktree_module else base_data,
                        snapshot,
                    )

        for line_record in line_records:
            is_added = line_record["change"] == "added"
            module = worktree_module if is_added else base_module
            snapshot = "working-tree" if is_added else "base"
            line_record["snapshot"] = snapshot
            line_record["symbols"] = (
                _symbol_evidence(module, line_record["line"], snapshot, touched)
                if supported
                else []
            )

        record: dict[str, Any] = {
            "path": path,
            "status": item["status"],
            "added": added_count,
            "deleted": deleted_count,
            "supported": supported,
            "reason": reason,
            "symbols": sorted(
                (
                    _symbol_record(symbol, change, snapshot)
                    for symbol, change, snapshot in touched.values()
                ),
                key=lambda symbol: (symbol["line"], symbol["qualname"]),
            ),
            "changes": line_records,
        }
        file_records.append(record)
        if reason:
            limitations.append(f"{path}：{reason}")

    impact_records = []
    for symbol, change, data, snapshot in impacts.values():
        node = {
            **_symbol_record(symbol, change, snapshot),
            "source": symbol.get("source", ""),
        }
        callers = _callers(symbol, data, snapshot) if symbol["kind"] != "module" else []
        impact_records.append({"symbol": node, "callers": callers})
    impact_records.sort(
        key=lambda entry: (
            entry["symbol"]["path"],
            entry["symbol"]["line"],
            entry["symbol"]["qualname"],
        )
    )

    return {
        "schema": _SCHEMA,
        "repo": str(project),
        "base": base,
        "base_revision": base_revision,
        "head": "working-tree",
        "files": file_records,
        "impacts": impact_records,
        "limitations": limitations,
    }


def _code(value: Any) -> str:
    value = str(value)
    max_run = max((len(run) for run in re.findall(r"`+", value)), default=0)
    delimiter = "`" * (max_run + 1)
    padding = " " if value.startswith(" ") and value.endswith(" ") else ""
    return f"{delimiter}{padding}{value}{padding}{delimiter}"


def render_markdown(report: dict[str, Any]) -> str:
    """Render a concise Chinese review map with source line references."""
    lines = [
        "# 变更审查地图",
        "",
        f"仓库：{_code(report.get('repo', ''))}",
        f"基准：{_code(report.get('base', 'HEAD'))}（{_code(report.get('base_revision', ''))}）",
        "目标：当前工作区",
        "",
        "新增行使用当前工作区行号，删除行使用基准版本行号。符号和调用者使用标注快照的行号。",
    ]
    files = report.get("files", [])
    if not files:
        lines.extend(["", "没有发现已跟踪文件的变更。"])
    else:
        lines.extend(["", "## 文件差异"])
        status_labels = {"A": "新增", "D": "删除", "M": "修改", "T": "类型变化"}
        for item in files:
            status = status_labels.get(item.get("status"), item.get("status", "变化"))
            lines.extend(
                [
                    "",
                    f"### {_code(item['path'])}（{status}，+{item.get('added', 0)} / -{item.get('deleted', 0)} 行）",
                ]
            )
            if not item.get("supported", False):
                lines.append(
                    f"无法进行符号分析：{item.get('reason') or '不支持的文件类型。'}"
                )
            if item.get("symbols"):
                lines.append("变更符号：")
                for symbol in item["symbols"]:
                    lines.append(
                        f"- {symbol['change']} {symbol['kind']} {_code(symbol['qualname'])}，"
                        f"{_code(symbol['path'] + ':' + str(symbol['line']))}"
                    )
            if item.get("changes"):
                lines.append("变更行：")
                for change in item["changes"]:
                    marker = "+" if change["change"] == "added" else "−"
                    location = _code(f"{item['path']}:{change['line']}")
                    content = change.get("content", "")
                    lines.append(f"- {marker} {location} {_code(content)}")

    if report.get("impacts"):
        lines.extend(["", "## 直接影响位置"])
        for impact in report["impacts"]:
            symbol = impact["symbol"]
            lines.extend(
                [
                    "",
                    f"### {symbol['change']} {symbol['kind']} {_code(symbol['qualname'])}",
                    f"{_code(symbol['path'] + ':' + str(symbol['line']))}（{symbol['snapshot']}）",
                ]
            )
            if symbol.get("source"):
                lines.append(f"定义源码：{_code(symbol['source'].strip())}")
            callers = impact.get("callers", [])
            if callers:
                lines.append("直接调用者：")
                for caller in callers:
                    location = _code(f"{caller['path']}:{caller['line']}")
                    source = caller.get("source", "").strip()
                    suffix = f"，{_code(source)}" if source else ""
                    lines.append(
                        f"- {_code(caller['qualname'])}，{location}（{caller['snapshot']}）{suffix}"
                    )
            else:
                lines.append("未发现直接调用者。")

    limitations = report.get("limitations", [])
    if limitations:
        lines.extend(["", "## 分析限制"])
        lines.extend(f"- {item}" for item in limitations)
    return "\n".join(lines) + "\n"


__all__ = ["analyze", "render_markdown"]
