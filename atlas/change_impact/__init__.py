"""Analyze changed Git files and their direct function callers."""

from __future__ import annotations

import html
import json
import os
import posixpath
import re
import subprocess
import tempfile
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Any

from codebase_atlas import indexer
from codebase_atlas.review_risk import _index_snapshot as _index_snapshot
from codebase_atlas.review_risk import (
    _line_changes,
    _specific_symbols,
    _symbol_key,
)

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def _git_environment() -> dict[str, str]:
    return {
        **os.environ,
        "GIT_ALLOW_PROTOCOL": "",
        "GIT_NO_LAZY_FETCH": "1",
        "GIT_OPTIONAL_LOCKS": "0",
    }


def _git(
    repo: Path, *arguments: str, check: bool = True
) -> subprocess.CompletedProcess[bytes]:
    result = subprocess.run(
        ["git", "-C", str(repo), *arguments],
        capture_output=True,
        check=False,
        env=_git_environment(),
    )
    if check and result.returncode:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(message or f"git {' '.join(arguments)} 执行失败")
    return result


def _resolve_revision(repo: Path, revision: str) -> str:
    result = _git(
        repo, "rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}"
    )
    return result.stdout.decode("ascii").strip()


def _changed_paths(repo: Path, base: str, head: str) -> list[dict[str, str]]:
    result = _git(
        repo,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--no-relative",
        "--name-status",
        "-z",
        base,
        head,
        "--",
    )
    fields = result.stdout.decode("utf-8", errors="surrogateescape").split("\0")
    return [
        {"status": fields[cursor][0], "path": fields[cursor + 1]}
        for cursor in range(0, len(fields) - 1, 2)
    ]


def _working_changes(repo: Path) -> list[dict[str, str]]:
    result = _git(repo, "diff", "--no-renames", "--name-status", "-z", "HEAD", "--")
    fields = result.stdout.decode("utf-8", errors="surrogateescape").split("\0")
    changed: list[dict[str, str]] = []
    cursor = 0
    while cursor < len(fields) and fields[cursor]:
        changed.append({"status": fields[cursor][0], "path": fields[cursor + 1]})
        cursor += 2

    untracked = _git(repo, "ls-files", "--others", "--exclude-standard", "-z")
    for path in untracked.stdout.decode("utf-8", errors="surrogateescape").split("\0"):
        if path and not any(item["path"] == path for item in changed):
            changed.append({"status": "?", "path": path})
    return sorted(changed, key=lambda item: item["path"])


def _working_line_changes(
    repo: Path, base: str, path: str, status: str
) -> tuple[list[tuple[int, int]], list[tuple[int, int]], int, int]:
    if status == "?":
        source = repo.joinpath(*PurePosixPath(path).parts)
        try:
            count = len(
                source.read_text(encoding="utf-8", errors="replace").splitlines()
            )
        except OSError:
            count = 0
        ranges = [(1, count)] if count else []
        return ranges, [], count, 0

    result = _git(
        repo,
        "diff",
        "--no-ext-diff",
        "--no-color",
        "--unified=0",
        base,
        "--",
        path,
    )
    added: list[tuple[int, int]] = []
    removed: list[tuple[int, int]] = []
    added_count = removed_count = 0
    for line in result.stdout.decode("utf-8", errors="replace").splitlines():
        match = _HUNK.match(line)
        if not match:
            continue
        old_start, old_count, new_start, new_count = match.groups()
        old_start, new_start = int(old_start), int(new_start)
        old_count, new_count = int(old_count or "1"), int(new_count or "1")
        if old_count:
            removed.append((old_start, old_start + old_count - 1))
        if new_count:
            added.append((new_start, new_start + new_count - 1))
        added_count += new_count
        removed_count += old_count
    return added, removed, added_count, removed_count


def _changed_line_records(
    repo: Path,
    base: str,
    head: str,
    path: str,
    base_module: dict[str, Any] | None,
    head_module: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    result = _git(
        repo,
        "diff",
        "--no-ext-diff",
        "--no-color",
        "--unified=0",
        base,
        head,
        "--",
        path,
    )
    lines: list[dict[str, Any]] = []
    old_line = new_line = 0
    in_hunk = False
    for line in result.stdout.decode("utf-8", errors="replace").splitlines():
        if line.startswith("diff --git "):
            in_hunk = False
            continue
        match = _HUNK.match(line)
        if match:
            old_start, old_count, new_start, new_count = match.groups()
            old_count = int(old_count or "1")
            new_count = int(new_count or "1")
            old_line = int(old_start) - (1 if old_count else 0)
            new_line = int(new_start) - (1 if new_count else 0)
            in_hunk = True
            continue
        if not in_hunk or not line or line.startswith("\\"):
            continue
        if line.startswith("-"):
            old_line += 1
            lines.append(
                {
                    "change": "deleted",
                    "line": old_line,
                    "content": line[1:],
                    "symbols": _symbols_at_line(base_module, old_line),
                }
            )
        elif line.startswith("+"):
            new_line += 1
            lines.append(
                {
                    "change": "added",
                    "line": new_line,
                    "content": line[1:],
                    "symbols": _symbols_at_line(head_module, new_line),
                }
            )
        elif line.startswith(" "):
            old_line += 1
            new_line += 1
    return lines


def _symbols_at_line(module: dict[str, Any] | None, line: int) -> list[dict[str, Any]]:
    if module is None:
        return []
    matches = _specific_symbols(module["symbols"], [(line, line)])
    return [
        {
            "id": symbol["id"],
            "name": symbol["name"],
            "qualname": symbol["qualname"],
            "kind": symbol["kind"],
            "path": symbol["path"],
            "line": symbol["lineno"],
        }
        for symbol in matches
    ]


def _snapshot(repo: Path, revision: str, destination: Path) -> None:
    tree = _git(repo, "ls-tree", "-r", "-z", "--full-tree", revision).stdout
    files: list[tuple[str, str]] = []
    for entry in tree.split(b"\0"):
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        mode, object_type, object_id = metadata.split()
        relative_name = raw_path.decode("utf-8", errors="surrogateescape")
        relative = PurePosixPath(relative_name)
        if (
            object_type != b"blob"
            or mode == b"120000"
            or relative.suffix not in {".py", ".rs"}
            or relative.is_absolute()
            or ".." in relative.parts
            or any(part in indexer.SKIP_DIRECTORIES for part in relative.parts)
        ):
            continue
        files.append((relative_name, object_id.decode("ascii")))

    if not files:
        return
    batch = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "--batch"],
        input="".join(f"{object_id}\n" for _, object_id in files).encode("ascii"),
        capture_output=True,
        check=False,
        env=_git_environment(),
    )
    if batch.returncode:
        message = batch.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(message or "读取 Git 源码快照失败")

    cursor = 0
    for relative_name, object_id in files:
        header_end = batch.stdout.index(b"\n", cursor)
        header = batch.stdout[cursor:header_end].split()
        if len(header) != 3 or header[1] != b"blob":
            raise ValueError(f"本地 Git 对象不可用：{object_id}（不会联网获取）")
        size = int(header[2])
        cursor = header_end + 1
        source = batch.stdout[cursor : cursor + size]
        cursor += size + 1
        target = destination.joinpath(*PurePosixPath(relative_name).parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source)


def _index_revision(repo: Path, revision: str, parent: Path) -> dict[str, Any]:
    # Keep the indexed project root name aligned with index_project(repo):
    # it is used when deriving module names for root-level package files.
    source = parent / repo.name
    source.mkdir(parents=True)
    _snapshot(repo, revision, source)
    (source / ".git").mkdir()
    return indexer.index_project(source)


def _index_maps(
    data: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    return (
        {_symbol_key(symbol): symbol for symbol in data["symbols"]},
        {module["path"]: module for module in data["modules"]},
    )


def _file_symbol(symbol: dict[str, Any], change: str) -> dict[str, Any]:
    return {
        "id": symbol["id"],
        "name": symbol["name"],
        "qualname": symbol["qualname"],
        "kind": symbol["kind"],
        "module": symbol["module"],
        "path": symbol["path"],
        "line": symbol["lineno"],
        "change": change,
    }


def _callers(symbol: dict[str, Any], data: dict[str, Any]) -> list[dict[str, Any]]:
    by_id = {item["id"]: item for item in data["symbols"]}
    found: dict[tuple[str, int], dict[str, Any]] = {}
    for reference in data["references"]:
        if reference.get("kind") != "call" or reference.get("to") != symbol["id"]:
            continue
        caller = by_id.get(reference.get("from"))
        path = caller["path"] if caller else reference["path"]
        line = reference["line"]
        found[(path, line)] = {
            "name": caller["name"] if caller else "模块级代码",
            "qualname": caller["qualname"] if caller else "<module>",
            "module": caller["module"] if caller else Path(path).stem,
            "path": path,
            "line": line,
            "source": reference.get("call_source", reference.get("source", "")),
            "confidence": reference.get("confidence", "heuristic"),
        }
    return sorted(
        found.values(), key=lambda item: (item["path"], item["line"], item["qualname"])
    )


def _normalize_file(repo: Path, value: str | Path) -> str:
    path = Path(value).expanduser()
    if path.is_absolute():
        try:
            path = path.resolve().relative_to(repo)
        except ValueError as error:
            raise ValueError(f"差异文件必须位于仓库中：{value}") from error
    normalized = posixpath.normpath(path.as_posix()).removeprefix("./")
    if normalized in {"", "."} or normalized == ".." or normalized.startswith("../"):
        raise ValueError(f"无效的仓库相对路径：{value}")
    return normalized


def analyze(
    repo: str | Path,
    *,
    base: str | None = None,
    head: str | None = None,
    working_tree: bool = False,
    files: Iterable[str | Path] | None = None,
    include_changed_lines: bool = False,
) -> dict[str, Any]:
    """Compare Git revisions or HEAD with the worktree and find direct callers."""
    project = Path(repo).expanduser().resolve()
    if not project.is_dir():
        raise ValueError(f"仓库目录不存在：{project}")
    if working_tree:
        if base is not None or head is not None:
            raise ValueError("工作区模式不能同时指定 --base 或 --head")
        base_revision = _resolve_revision(project, "HEAD")
        head_revision = None
        changed = _working_changes(project)
        base_label, head_label = "HEAD", "工作区"
    else:
        if base is None or head is None:
            raise ValueError("比较提交时必须同时提供 base 和 head")
        try:
            base_revision = _resolve_revision(project, base)
        except ValueError as error:
            raise ValueError(f"无法解析 base 修订 {base!r}：{error}") from error
        try:
            head_revision = _resolve_revision(project, head)
        except ValueError as error:
            raise ValueError(f"无法解析 head 修订 {head!r}：{error}") from error
        changed = _changed_paths(project, base_revision, head_revision)
        base_label, head_label = base, head

    if files:
        requested = {_normalize_file(project, value) for value in files}
        changed_paths = {item["path"] for item in changed}
        missing = sorted(requested - changed_paths)
        if missing:
            raise ValueError("指定文件没有出现在本次 Git 差异中：" + "、".join(missing))
        changed = [item for item in changed if item["path"] in requested]

    if not working_tree and not changed:
        return {
            "repo": str(project),
            "base": base_label,
            "head": head_label,
            "files": [],
            "impacts": [],
            "modules": [],
        }

    with tempfile.TemporaryDirectory(prefix="atlas-change-impact-") as temporary:
        work = Path(temporary)
        base_data = _index_revision(project, base_revision, work / "base")
        if head_revision is None:
            head_data = indexer.index_project(project)
        else:
            head_data = _index_revision(project, head_revision, work / "head")

    base_symbols, base_modules = _index_maps(base_data)
    head_symbols, head_modules = _index_maps(head_data)
    impacts: dict[tuple[str, str, str], tuple[dict[str, Any], str, dict[str, Any]]] = {}
    file_records: list[dict[str, Any]] = []

    for item in changed:
        path, status = item["path"], item["status"]
        if working_tree:
            added_ranges, removed_ranges, added_count, removed_count = (
                _working_line_changes(project, base_revision, path, status)
            )
        else:
            assert head_revision is not None
            added_ranges, removed_ranges, added_count, removed_count = _line_changes(
                project, base_revision, head_revision, path
            )

        current_module, old_module = head_modules.get(path), base_modules.get(path)
        new_symbols = (
            _specific_symbols(current_module["symbols"], added_ranges)
            if current_module and added_ranges
            else []
        )
        old_symbols = (
            _specific_symbols(old_module["symbols"], removed_ranges)
            if old_module and removed_ranges
            else []
        )
        file_symbols: list[dict[str, Any]] = []

        for old_symbol in old_symbols:
            key = _symbol_key(old_symbol)
            current = head_symbols.get(key)
            symbol, change, data = (
                (current, "modified", head_data)
                if current
                else (old_symbol, "deleted", base_data)
            )
            impacts[key] = symbol, change, data
            file_symbols.append(_file_symbol(symbol, change))

        for symbol in new_symbols:
            key = _symbol_key(symbol)
            change = "modified" if key in base_symbols else "added"
            impacts[key] = symbol, change, head_data
            if not any(
                entry["qualname"] == symbol["qualname"] for entry in file_symbols
            ):
                file_symbols.append(_file_symbol(symbol, change))

        if (
            not file_symbols
            and (current_module or old_module)
            and (added_ranges or removed_ranges)
        ):
            module = current_module or old_module
            data = head_data if current_module else base_data
            change = (
                "modified"
                if current_module and old_module
                else "added"
                if current_module
                else "deleted"
            )
            line = added_ranges[0][0] if added_ranges else 1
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
            impacts[key] = synthetic, change, data
            file_symbols.append(_file_symbol(synthetic, change))

        file_record = {
            "path": path,
            "status": status,
            "added": added_count,
            "deleted": removed_count,
            "symbols": sorted(
                file_symbols,
                key=lambda symbol: (symbol["line"], symbol["qualname"]),
            ),
        }
        if include_changed_lines and not working_tree:
            assert head_revision is not None
            file_record["changes"] = _changed_line_records(
                project,
                base_revision,
                head_revision,
                path,
                old_module,
                current_module,
            )
        file_records.append(file_record)

    impact_records = []
    module_records: dict[str, dict[str, Any]] = {}
    for symbol, change, data in impacts.values():
        callers = _callers(symbol, data) if symbol["kind"] != "module" else []
        node = {
            **_file_symbol(symbol, change),
            "source": symbol.get("source", ""),
        }
        impact_records.append({"symbol": node, "callers": callers})
        changed_module = module_records.setdefault(
            symbol["module"],
            {
                "name": symbol["module"],
                "path": symbol["path"],
                "changed": 0,
                "callers": 0,
                "caller_modules": set(),
            },
        )
        changed_module["changed"] += 1
        changed_module["callers"] += len(callers)
        for caller in callers:
            record = module_records.setdefault(
                caller["module"],
                {
                    "name": caller["module"],
                    "path": caller["path"],
                    "changed": 0,
                    "callers": 0,
                    "caller_modules": set(),
                },
            )
            record["caller_modules"].add(symbol["module"])

    impact_records.sort(
        key=lambda entry: (
            entry["symbol"]["path"],
            entry["symbol"]["line"],
            entry["symbol"]["qualname"],
        )
    )
    modules = []
    for record in module_records.values():
        modules.append({**record, "caller_modules": sorted(record["caller_modules"])})
    modules.sort(key=lambda item: item["name"])
    return {
        "repo": str(project),
        "base": base_label,
        "head": head_label,
        "files": file_records,
        "impacts": impact_records,
        "modules": modules,
    }


def render_terminal(report: dict[str, Any]) -> str:
    lines = [
        f"Git 改动影响分析：{Path(report['repo']).name}（{report['base']} → {report['head']}）"
    ]
    if not report["files"]:
        return lines[0] + "\n没有发现差异文件。\n"
    lines.extend(["", f"差异文件（{len(report['files'])}）"])
    for file in report["files"]:
        lines.append(
            f"  {file['status']} {file['path']}（+{file['added']}/-{file['deleted']} 行）"
        )
        for symbol in file["symbols"]:
            lines.append(
                f"    {symbol['change']} {symbol['kind']}：{symbol['qualname']}（{symbol['path']}:{symbol['line']}）"
            )

    lines.extend(["", "受影响函数与直接调用者"])
    if not report["impacts"]:
        lines.append("  未在差异行中发现可定位的函数或模块符号。")
    for impact in report["impacts"]:
        symbol = impact["symbol"]
        lines.append(
            f"  {symbol['change']} {symbol['qualname']}（{symbol['path']}:{symbol['line']}）"
        )
        if impact["callers"]:
            for caller in impact["callers"]:
                lines.append(
                    f"    调用者：{caller['module']}.{caller['qualname']}（{caller['path']}:{caller['line']}）"
                )
        else:
            lines.append("    未发现直接调用者。")

    lines.extend(["", "相关模块摘要"])
    if not report["modules"]:
        lines.append("  无。")
    for module in report["modules"]:
        caller_modules = "、".join(module["caller_modules"])
        suffix = f"；调用者模块：{caller_modules}" if caller_modules else ""
        lines.append(
            f"  {module['name']}（{module['path']}）：改动符号 {module['changed']} 个，直接调用者 {module['callers']} 个{suffix}"
        )
    return "\n".join(lines) + "\n"


def render_changed_symbols_terminal(report: dict[str, Any]) -> str:
    lines = [
        f"Git 变更符号定位：{Path(report['repo']).name}（{report['base']} → {report['head']}）"
    ]
    if not report["files"]:
        return lines[0] + "\n没有发现差异文件。\n"
    lines.extend(["", f"差异文件（{len(report['files'])}）"])
    status_labels = {"A": "新增", "D": "删除", "M": "修改", "T": "类型变化"}
    for file in report["files"]:
        status = status_labels.get(file["status"], file["status"])
        lines.append(
            f"  {status} {file['path']}（+{file['added']}/-{file['deleted']} 行）"
        )
        for change in file.get("changes", []):
            marker = "+" if change["change"] == "added" else "-"
            owner = (
                "；".join(
                    f"{symbol['kind']} {symbol['qualname']}（{symbol['path']}:{symbol['line']}）"
                    for symbol in change["symbols"]
                )
                or "未映射到符号"
            )
            lines.append(
                f"    {marker} {change['line']} | {change['content']}  → {owner}"
            )
    return "\n".join(lines) + "\n"


def render_changed_symbols_json(report: dict[str, Any]) -> str:
    payload = {
        "schema": "codebase-atlas.git-changed-symbols.v1",
        "data": {
            "repo": report["repo"],
            "base": report["base"],
            "head": report["head"],
            "files": [
                {
                    "path": file["path"],
                    "status": file["status"],
                    "added": file["added"],
                    "deleted": file["deleted"],
                    "changes": file.get("changes", []),
                }
                for file in report["files"]
            ],
        },
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def render_html(report: dict[str, Any]) -> str:
    """Render a self-contained report with links to exact source excerpts."""

    def esc(value: object) -> str:
        return html.escape(str(value), quote=True)

    impact_ids: dict[str, str] = {}
    for index, impact in enumerate(report["impacts"], 1):
        impact_ids.setdefault(impact["symbol"]["path"], f"#impact-{index}")

    parts = [
        "<!doctype html>",
        '<html lang="zh-CN"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>Git 改动影响分析：{esc(Path(report['repo']).name)}</title>",
        "<style>body{max-width:1000px;margin:2rem auto;padding:0 1rem;font:16px/1.55 system-ui,sans-serif;color:#20242a}code,pre{font-family:ui-monospace,monospace}article,li.module{border:1px solid #d8dee8;border-radius:8px;padding:1rem;margin:1rem 0}pre{white-space:pre-wrap;background:#f5f7fa;padding:.8rem;overflow:auto}a{color:#1458a6}.meta{color:#596273}</style>",
        "</head><body>",
        f"<h1>Git 改动影响分析：{esc(Path(report['repo']).name)}</h1>",
        f"<p>比较范围：<code>{esc(report['base'])}</code> → <code>{esc(report['head'])}</code></p>",
        f"<section><h2>差异文件（{len(report['files'])}）</h2><ul>",
    ]
    for file in report["files"]:
        impact_href = impact_ids.get(file["path"])
        path_label = f"<code>{esc(file['path'])}</code>"
        if impact_href:
            path_label = f'<a href="{impact_href}">{path_label}</a>'
        parts.append(
            f"<li>{path_label} "
            f"{esc(file['status'])}（+{file['added']}/-{file['deleted']} 行）</li>"
        )
    parts.append("</ul></section><section><h2>受影响函数与直接调用者</h2>")
    if not report["impacts"]:
        parts.append("<p>未在差异行中发现可定位的函数或模块符号。</p>")
    for index, impact in enumerate(report["impacts"], 1):
        symbol = impact["symbol"]
        parts.extend(
            [
                f'<article id="impact-{index}"><h3>{esc(symbol["change"])} {esc(symbol["qualname"])}</h3>',
                f'<p class="meta">{esc(symbol["path"])}:{symbol["line"]} · {esc(symbol["module"])}</p>',
            ]
        )
        if symbol["source"]:
            parts.append(
                f'<h4>函数源码</h4><pre id="symbol-source-{index}"><code>{esc(symbol["source"])}</code></pre>'
            )
            parts.append(
                f'<p><a href="#symbol-source-{index}">查看源码摘录（{esc(symbol["path"])}:{symbol["line"]}）</a></p>'
            )
        parts.append("<h4>直接调用者</h4>")
        if not impact["callers"]:
            parts.append("<p>未发现直接调用者。</p>")
        else:
            parts.append("<ul>")
            for caller_index, caller in enumerate(impact["callers"], 1):
                source_id = f"caller-source-{index}-{caller_index}"
                location = f"{esc(caller['path'])}:{esc(caller['line'])}"
                caller_location = (
                    f'<a href="#{source_id}">{location}</a>'
                    if caller["source"]
                    else location
                )
                parts.append(
                    f"<li>{esc(caller['module'])}.{esc(caller['qualname'])} "
                    f"（{caller_location}）"
                )
                if caller["source"]:
                    parts.append(
                        f'<pre id="{source_id}"><code>{esc(caller["source"])}</code></pre>'
                    )
                parts.append("</li>")
            parts.append("</ul>")
        parts.append("</article>")
    parts.append("</section><section><h2>相关模块摘要</h2><ul>")
    for module in report["modules"]:
        caller_modules = "、".join(module["caller_modules"]) or "无"
        parts.append(
            f'<li class="module"><code>{esc(module["name"])}</code>（{esc(module["path"])}）：'
            f"改动符号 {module['changed']} 个，直接调用者 {module['callers']} 个；"
            f"调用者模块：{esc(caller_modules)}</li>"
        )
    parts.extend(["</ul></section></body></html>", ""])
    return "\n".join(parts)
