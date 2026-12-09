"""File and symbol Git timelines with an offline HTML report."""

from __future__ import annotations

import html
import json
from pathlib import Path, PurePosixPath
from typing import Any

from codebase_atlas.history import GitHistory
from codebase_atlas.indexer import index_project


def _base_report(query: str, project: Path, kind: str) -> dict[str, Any]:
    return {
        "available": False,
        "reason": None,
        "query": query,
        "kind": kind,
        "project": str(project),
        "path": None,
        "symbol": None,
        "location": None,
        "commits": [],
    }


def _repository_path(project: Path, query: str) -> str:
    candidate = Path(query).expanduser()
    if candidate.is_absolute():
        try:
            relative = candidate.resolve().relative_to(project)
        except ValueError as error:
            raise ValueError("文件必须位于指定仓库目录中。") from error
        if not relative.parts:
            raise ValueError("请提供仓库内的文件路径，而不是仓库目录。")
        return relative.as_posix()

    path = PurePosixPath(query.replace("\\", "/"))
    if (
        not path.parts
        or path.is_absolute()
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise ValueError("请提供仓库内的相对文件路径。")
    return path.as_posix()


def _find_symbol(index: dict[str, Any], query: str) -> list[dict[str, Any]]:
    sought = query.casefold()
    matches = []
    for symbol in index.get("symbols", []):
        identifiers = {
            str(symbol.get("id", "")),
            str(symbol.get("name", "")),
            str(symbol.get("qualname", "")),
            f"{symbol.get('module', '')}.{symbol.get('qualname', '')}",
        }
        if sought in {identifier.casefold() for identifier in identifiers}:
            matches.append(symbol)
    return matches


def _source_preview(
    project: Path, path: str, line: int
) -> tuple[int, list[dict[str, Any]]]:
    source_path = project / path
    if not source_path.is_file():
        return line, []
    try:
        lines = source_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return line, []

    first = max(1, line - 3)
    last = min(len(lines), max(line + 7, first + 11))
    return first, [
        {"line": number, "text": lines[number - 1]} for number in range(first, last + 1)
    ]


def _location(project: Path, path: str, line: int) -> dict[str, Any]:
    source_path = project / path
    first_line, preview = _source_preview(project, path, line)
    source_uri = None
    if source_path.is_file():
        try:
            source_uri = f"{source_path.resolve().as_uri()}#L{line}"
        except (OSError, ValueError):
            source_uri = None
    return {
        "path": path,
        "line": line,
        "source_uri": source_uri,
        "preview_start": first_line,
        "preview": preview,
    }


def _git_path(history: GitHistory, relative_path: str) -> str:
    if history.git_root is None:
        return relative_path
    try:
        project_prefix = history.project.relative_to(history.git_root).as_posix()
    except ValueError:
        return relative_path
    if project_prefix == ".":
        return relative_path
    return f"{project_prefix}/{relative_path}"


def _project_path(history: GitHistory, git_path: str) -> str | None:
    if history.git_root is None:
        return git_path
    try:
        project_prefix = history.project.relative_to(history.git_root).as_posix()
    except ValueError:
        return None
    if project_prefix == ".":
        return git_path
    try:
        return PurePosixPath(git_path).relative_to(project_prefix).as_posix()
    except ValueError:
        return None


def _load_index(project: Path, atlas_dir: str | Path | None) -> dict[str, Any]:
    if atlas_dir is None:
        return index_project(project)

    index_path = Path(atlas_dir).expanduser().resolve() / "index.json"
    try:
        data = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"无法读取索引文件 {index_path}：{error}") from error
    if not isinstance(data, dict):
        raise TypeError(f"索引文件格式无效（需要 JSON 对象）：{index_path}")
    symbols = data.get("symbols", [])
    if not isinstance(symbols, list) or any(
        not isinstance(symbol, dict) for symbol in symbols
    ):
        raise TypeError(f"索引文件中的 symbols 格式无效：{index_path}")

    source_root = data.get("source_root")
    if source_root:
        indexed_project = (index_path.parent / source_root).resolve()
        if indexed_project != project:
            raise ValueError("指定的索引不属于当前仓库目录。")
    return data


def _patches_for(
    history: GitHistory,
    commits: list[dict[str, Any]],
    git_path: str,
    path_by_commit: dict[str, str] | None = None,
    line_patches: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    results = []
    tracked_path = git_path
    for entry in commits:
        tracked_path = (path_by_commit or {}).get(entry["hash"], tracked_path)
        patch = ""
        if tracked_path in entry.get("files", []):
            patch_path = _project_path(history, tracked_path)
            previous_repo_path = None
            for rename in entry.get("renames", []):
                if rename.get("to") == tracked_path:
                    previous_repo_path = str(rename["from"])
                    break
            if patch_path is None:
                diff_result = {"available": False}
            elif line_patches is not None:
                diff_result = {
                    "available": True,
                    "patch": line_patches.get(entry["hash"], ""),
                }
            else:
                diff_result = history.file_patch(
                    entry["hash"],
                    patch_path,
                    previous_repo_path=previous_repo_path,
                )
            if diff_result.get("available"):
                patch = str(diff_result.get("patch", ""))
        for rename in entry.get("renames", []):
            if rename.get("to") == tracked_path:
                tracked_path = str(rename["from"])
        results.append(
            {
                **entry,
                "path": git_path,
                "patch": patch,
                "additions": sum(
                    line.startswith("+") and not line.startswith("+++")
                    for line in patch.splitlines()
                ),
                "deletions": sum(
                    line.startswith("-") and not line.startswith("---")
                    for line in patch.splitlines()
                ),
            }
        )
    return results


def analyze(
    repo: str | Path,
    query: str,
    *,
    kind: str = "auto",
    limit: int = 20,
    atlas_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Resolve a repository file or symbol and collect its Git timeline."""
    project = Path(repo).expanduser().resolve()
    report = _base_report(query, project, kind)
    if kind not in {"auto", "file", "symbol"}:
        report["reason"] = "查询类型必须是 auto、file 或 symbol。"
        return report

    history = GitHistory(project)
    if not history.available:
        report["reason"] = history.reason
        return report

    resolved_kind = kind
    symbol: dict[str, Any] | None = None
    try:
        relative_path = _repository_path(project, query)
        candidate = project / relative_path
        if kind == "auto" and candidate.is_file():
            resolved_kind = "file"
        elif kind == "auto" or kind == "symbol":
            index = _load_index(project, atlas_dir)
            matches = _find_symbol(index, query)
            if len(matches) > 1:
                report["reason"] = (
                    f"符号“{query}”匹配到 {len(matches)} 个定义，请使用完整限定名。"
                )
                return report
            if matches:
                symbol = matches[0]
                resolved_kind = "symbol"
                relative_path = str(symbol["path"])
            elif kind == "symbol" or not candidate.is_file():
                report["reason"] = f"找不到文件或符号“{query}”。"
                return report
            else:
                resolved_kind = "file"

        if resolved_kind == "file":
            line = 1
            result = history.file_history(relative_path, limit=limit)
        else:
            if symbol is None:
                report["reason"] = f"找不到符号“{query}”。"
                return report
            line = int(symbol.get("lineno", symbol.get("start_lineno", 1)))
            start, end = history.head_line_range(
                relative_path,
                int(symbol.get("start_lineno", line)),
                int(symbol.get("end_lineno", line)),
            )
            result = history.file_history(
                relative_path,
                start=start,
                end=end,
                limit=limit,
            )
    except (OSError, TypeError, ValueError, KeyError) as error:
        report["reason"] = str(error)
        return report

    report["kind"] = resolved_kind
    report["path"] = relative_path
    report["location"] = _location(project, relative_path, line)
    if symbol is not None:
        report["symbol"] = {
            key: symbol[key]
            for key in (
                "id",
                "name",
                "qualname",
                "kind",
                "path",
                "lineno",
                "start_lineno",
                "end_lineno",
            )
            if key in symbol
        }

    if not result.get("available"):
        report["reason"] = result.get("reason")
        return report

    path_by_commit = None
    patches_by_commit = None
    if symbol is not None:
        symbol_patch_result = history.line_patches(
            relative_path,
            int(symbol.get("start_lineno", line)),
            int(symbol.get("end_lineno", line)),
            limit=limit,
        )
        if symbol_patch_result.get("available"):
            patches_by_commit = symbol_patch_result.get("patches", {})
        file_history = history.file_history(relative_path, limit=100)
        if file_history.get("available"):
            path_by_commit = {}
            tracked_path = _git_path(history, relative_path)
            for entry in file_history.get("commits", []):
                path_by_commit[entry["hash"]] = tracked_path
                for rename in entry.get("renames", []):
                    if rename.get("to") == tracked_path:
                        tracked_path = str(rename["from"])
                        break

    report["available"] = True
    report["commits"] = _patches_for(
        history,
        result.get("commits", []),
        _git_path(history, relative_path),
        path_by_commit,
        patches_by_commit,
    )
    return report


def render_text(report: dict[str, Any]) -> str:
    """Render a concise Simplified Chinese terminal timeline."""
    symbol = report.get("symbol") or {}
    subject = symbol.get("qualname") or report.get("path") or report.get("query", "")
    lines = [f"Git 演进：{subject}"]
    location = report.get("location")
    if location:
        lines.append(f"源码位置：{location['path']}:{location['line']}")
    if not report.get("available"):
        lines.append(str(report.get("reason") or "无法读取 Git 历史。"))
        return "\n".join(lines) + "\n"

    commits = report.get("commits", [])
    lines.append(f"提交数：{len(commits)}")
    for commit in commits:
        lines.append(
            f"\n{commit.get('date', '')}  {commit.get('author', '未知作者')}  "
            f"{commit.get('short_hash', '')}"
        )
        lines.append(f"  {commit.get('subject', '')}")
        lines.append(
            f"  差异摘要：新增 {commit.get('additions', 0)} 行，"
            f"删除 {commit.get('deletions', 0)} 行"
        )
    if not commits:
        lines.append("没有找到相关提交。")
    return "\n".join(lines) + "\n"


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def render_html(report: dict[str, Any]) -> str:
    """Render a standalone, clickable HTML timeline with expandable patches."""
    symbol = report.get("symbol") or {}
    subject = symbol.get("qualname") or report.get("path") or report.get("query", "")
    location = report.get("location") or {}
    source_uri = location.get("source_uri")
    source_link = (
        f'<a href="{_escape(source_uri)}">在本机打开源码 ↗</a>'
        if source_uri
        else '<span class="muted">当前工作区中没有此文件</span>'
    )

    commit_cards = []
    for commit in report.get("commits", []):
        patch = commit.get("patch", "")
        short_hash = commit.get("short_hash", "")
        source_action = (
            f'<a href="{_escape(source_uri)}">在文件中打开此位置 ↗</a>'
            if source_uri
            else '<a href="#current-source">查看源码预览 ↗</a>'
        )
        commit_cards.append(
            '<article class="commit">'
            '<div class="meta">'
            f"<time>{_escape(commit.get('date', ''))}</time>"
            f"<span>{_escape(commit.get('author', '未知作者'))}</span>"
            f'<code title="{_escape(commit.get("hash", ""))}">{_escape(short_hash)}</code>'
            "</div>"
            f"<h2>{_escape(commit.get('subject', ''))}</h2>"
            f'<p class="stats">目标文件差异：<b>+{commit.get("additions", 0)}</b>'
            f" <b>−{commit.get('deletions', 0)}</b></p>"
            f'<p><a href="#current-source">查看当前源码预览 ↗</a> · {source_action}</p>'
            "<details><summary>展开本次提交差异</summary>"
            f"<pre>{_escape(patch) if patch else '该提交没有可显示的文本差异。'}</pre>"
            "</details></article>"
        )
    commits_html = "\n".join(commit_cards) or '<p class="empty">没有找到相关提交。</p>'

    preview_rows = []
    source_uri_base = source_uri.rsplit("#L", 1)[0] if source_uri else None
    for item in location.get("preview", []):
        class_name = (
            "source-line current"
            if item["line"] == location.get("line")
            else "source-line"
        )
        line_uri = (
            f"{source_uri_base}#L{item['line']}"
            if source_uri_base
            else f"#L{item['line']}"
        )
        preview_rows.append(
            f'<div class="{class_name}" id="L{item["line"]}">'
            f'<a href="{_escape(line_uri)}">{item["line"]}</a>'
            f"<code>{_escape(item['text'])}</code></div>"
        )
    preview_html = "\n".join(preview_rows) or '<p class="muted">当前源码不可用。</p>'
    symbol_kind = symbol.get("kind")
    symbol_label = f"{symbol_kind} · " if symbol_kind else ""

    if not report.get("available"):
        status = f'<p class="error">{_escape(report.get("reason") or "无法读取 Git 历史。")}</p>'
    else:
        status = (
            f'<p class="summary">共找到 {len(report.get("commits", []))} 次相关提交</p>'
        )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Git 演进 · {_escape(subject)}</title>
<style>
:root {{ color-scheme: light; font-family: Inter, "Noto Sans CJK SC", sans-serif; color: #17211b; background: #f2f4ef; }}
* {{ box-sizing: border-box; }}
body {{ max-width: 1040px; margin: 0 auto; padding: 36px 24px 64px; }}
header {{ padding: 28px; border-radius: 16px; background: #183b31; color: #f3f7f1; }}
header h1 {{ margin: 6px 0 10px; font-size: clamp(1.55rem, 4vw, 2.2rem); overflow-wrap: anywhere; }}
.eyebrow, .muted {{ color: #8da198; }}
header .eyebrow {{ color: #b9d5c5; }}
a {{ color: #246b4e; }}
header a {{ color: #c8f0d5; }}
.columns {{ display: grid; grid-template-columns: minmax(0, 1fr) minmax(280px, .8fr); gap: 22px; margin-top: 22px; align-items: start; }}
.commit, .source {{ background: white; border: 1px solid #dce4db; border-radius: 12px; padding: 18px; margin-bottom: 14px; box-shadow: 0 5px 18px #1b382610; }}
.meta {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; color: #59685f; font-size: .85rem; }}
.meta code {{ margin-left: auto; color: #66766c; }}
.commit h2 {{ font-size: 1.05rem; margin: 12px 0 6px; overflow-wrap: anywhere; }}
.stats, .summary {{ color: #647168; }}
.stats b:first-child {{ color: #18814d; }} .stats b:last-child {{ color: #bd4b3a; }}
details {{ border-top: 1px solid #e4e9e3; margin-top: 14px; padding-top: 12px; }}
summary {{ color: #246b4e; cursor: pointer; font-weight: 600; }}
pre {{ max-height: 28rem; overflow: auto; padding: 14px; border-radius: 8px; background: #17211b; color: #d9e8da; font: .8rem/1.55 "IBM Plex Mono", monospace; white-space: pre; }}
.source h2 {{ margin-top: 0; font-size: 1rem; }}
.source-path {{ display: block; overflow-wrap: anywhere; margin: 8px 0 14px; color: #536358; font-size: .85rem; }}
.source-code {{ overflow: auto; border-radius: 8px; padding: 8px 0; background: #f7f8f5; font: .78rem/1.6 "IBM Plex Mono", monospace; }}
.source-line {{ display: flex; min-width: max-content; gap: 14px; padding: 0 12px; }}
.source-line a {{ min-width: 30px; color: #87948a; text-align: right; text-decoration: none; }}
.source-line code {{ white-space: pre; color: #293b30; }}
.source-line.current {{ background: #e2f3e7; }} .source-line.current a {{ color: #246b4e; font-weight: 700; }}
.error {{ color: #a5372a; }} .empty {{ color: #66766c; padding: 12px; }}
@media (max-width: 740px) {{ body {{ padding: 18px 12px 40px; }} .columns {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
<header><p class="eyebrow">{_escape(symbol_label)}Git 演进时间线</p>
<h1>{_escape(subject)}</h1>
<p>源码位置：{_escape(location.get("path", ""))}:{_escape(location.get("line", ""))}</p>
{source_link}{status}</header>
<main class="columns"><section aria-label="提交时间线">{commits_html}</section>
<aside class="source" id="current-source"><h2>当前源码</h2>
<span class="source-path">{_escape(location.get("path", ""))}:{_escape(location.get("line", ""))}</span>
{source_link}<div class="source-code">{preview_html}</div></aside></main>
</body>
</html>
"""
