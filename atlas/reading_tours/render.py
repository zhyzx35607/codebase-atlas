from __future__ import annotations

import hashlib
import html
from pathlib import Path
from typing import Any

from atlas.file_history import analyze as analyze_file_history


def _escape(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _current_excerpt(
    root: Path, step: dict[str, Any], symbols: dict[str, dict[str, Any]]
) -> tuple[str | None, str | None]:
    source = step.get("source") or {}
    relative = str(source.get("path", ""))
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None, "记录的文件路径已超出项目目录；请维护该步骤。"
    if not candidate.is_file():
        return None, "记录的源码文件已不存在；请维护该步骤。"

    start = int(source.get("start_line") or 0)
    end = int(source.get("end_line") or 0)
    if source.get("type") == "symbol":
        symbol = symbols.get(str(source.get("symbol_id") or ""))
        if symbol is None:
            return None, "索引中已找不到原符号；源码位置可能已变更，请维护该步骤。"
        current_start = int(symbol.get("start_lineno") or symbol.get("lineno") or 0)
        current_end = int(symbol.get("end_lineno") or symbol.get("lineno") or 0)
        if (
            symbol.get("path") != relative
            or current_start != start
            or current_end != end
        ):
            return None, "符号位置已变化；源码位置可能已变更，请维护该步骤。"

    try:
        lines = candidate.read_text(encoding="utf-8").splitlines(keepends=True)
    except (OSError, UnicodeDecodeError):
        return None, "源码文件无法读取；请维护该步骤。"
    if start < 1 or end < start or end > len(lines):
        return None, "记录的行范围已超出当前文件；源码位置可能已变更，请维护该步骤。"

    excerpt = "".join(lines[start - 1 : end])
    digest = hashlib.sha256(excerpt.encode("utf-8")).hexdigest()
    if digest != source.get("sha256"):
        return None, "源码位置可能已变更，请维护该步骤。当前代码未显示，以免误导。"
    if source.get("type") == "range" and source.get("context_sha256"):
        context = "".join(lines[max(0, start - 3) : start - 1])
        context += "\0"
        context += "".join(lines[end : min(len(lines), end + 2)])
        context_digest = hashlib.sha256(context.encode("utf-8")).hexdigest()
        if context_digest != source["context_sha256"]:
            return None, "源码周边上下文已变化；源码位置可能已变更，请维护该步骤。"
    return excerpt, None


def _numbered_code(excerpt: str, start_line: int) -> str:
    rows = []
    for offset, line in enumerate(excerpt.splitlines(), start=0):
        rows.append(
            f'<span class="line-number">{start_line + offset:>4}</span> {_escape(line)}'
        )
    return "\n".join(rows)


def _file_history(root: Path, path: str) -> str:
    """Render a small, self-contained history timeline for a source file."""
    report = analyze_file_history(root, path, limit=10)
    commits = report.get("commits", [])
    if not report.get("available"):
        return (
            '<section class="file-history"><h3>Git 修改历史</h3>'
            '<p class="history-empty">当前项目没有可用的 Git 提交历史。</p></section>'
        )
    if not commits:
        return (
            '<section class="file-history"><h3>Git 修改历史</h3>'
            '<p class="history-empty">没有找到此文件的提交记录。</p></section>'
        )

    rows = []
    for commit in commits:
        short_hash = str(commit.get("short_hash") or commit.get("hash", "")[:7])
        patch = str(commit.get("patch") or "")
        diff = (
            f"<pre><code>{_escape(patch)}</code></pre>"
            if patch
            else '<p class="history-empty">此提交没有可用的文本差异。</p>'
        )
        rows.append(
            '<details class="history-commit">'
            '<summary><span class="commit-date">'
            f"{_escape(str(commit.get('date') or '')[:10])}</span> "
            f"<code>{_escape(short_hash)}</code> "
            f"{_escape(commit.get('subject') or '（无提交说明）')}"
            "</summary>"
            '<p class="commit-author">作者：'
            f"{_escape(commit.get('author') or '未知')} · "
            f"+{int(commit.get('additions') or 0)} / -{int(commit.get('deletions') or 0)}"
            "</p>"
            f"{diff}</details>"
        )
    return (
        '<section class="file-history"><h3>Git 修改历史</h3>'
        f'<p class="history-count">最近 {len(commits)} 次提交，展开条目可查看变更差异。</p>'
        f"{''.join(rows)}</section>"
    )


def render_html(
    root: Path, tour: dict[str, Any], symbols: dict[str, dict[str, Any]]
) -> str:
    steps = tour.get("steps", [])
    nav = []
    sections = []
    for number, step in enumerate(steps, start=1):
        anchor = f"step-{number}"
        title = str(step.get("title") or f"步骤 {number}")
        explanation = str(step.get("explanation") or "")
        source = step.get("source") or {}
        path = str(source.get("path") or "未知文件")
        start = int(source.get("start_line") or 0)
        end = int(source.get("end_line") or start)
        location = f"{path}:{start}" if start == end else f"{path}:{start}-{end}"
        nav.append(
            f'<a href="#{_escape(anchor)}"><span>{number:02}</span> {_escape(title)}</a>'
        )
        excerpt, stale_reason = _current_excerpt(root, step, symbols)
        if stale_reason:
            code = (
                '<div class="stale" role="status"><strong>需要维护此步骤</strong>'
                f"<p>{_escape(stale_reason)}</p></div>"
            )
        else:
            code = f"<pre><code>{_numbered_code(excerpt or '', start)}</code></pre>"
        history = _file_history(root, path) if path != "未知文件" else ""
        sections.append(
            f'<article id="{_escape(anchor)}" class="step">'
            f'<div class="step-heading"><span class="step-number">第 {number} 步</span>'
            f"<h2>{_escape(title)}</h2></div>"
            f'<p class="explanation">{_escape(explanation)}</p>'
            f'<p class="location">源码位置：<code>{_escape(location)}</code></p>'
            f"{code}{history}</article>"
        )

    if not steps:
        sections.append(
            '<p class="empty">这条路线还没有步骤。请先添加入口函数、核心类或关键文件位置。</p>'
        )
    title = str(tour.get("name") or "项目源码阅读路线")
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_escape(title)} · 源码阅读路线</title>
  <style>
    :root {{ color-scheme: light; --ink: #18312d; --muted: #60736e; --line: #dce6e2; --accent: #087e68; --paper: #fff; --canvas: #f2f6f4; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; color: var(--ink); background: var(--canvas); font: 16px/1.65 system-ui, -apple-system, "Segoe UI", sans-serif; }}
    header {{ padding: 30px max(24px, calc((100vw - 1180px) / 2)); background: #153c35; color: #fff; }}
    header p {{ margin: 4px 0 0; color: #c4d9d3; }}
    h1 {{ margin: 0; font-size: clamp(24px, 4vw, 34px); line-height: 1.25; }}
    .layout {{ display: grid; grid-template-columns: minmax(210px, 280px) minmax(0, 1fr); gap: 28px; max-width: 1180px; margin: 28px auto; padding: 0 24px; align-items: start; }}
    nav {{ position: sticky; top: 20px; display: grid; gap: 5px; padding: 16px; background: var(--paper); border: 1px solid var(--line); border-radius: 12px; }}
    nav strong {{ margin: 0 8px 6px; }}
    nav a {{ display: flex; gap: 10px; padding: 8px; color: var(--ink); text-decoration: none; border-radius: 7px; }}
    nav a:hover {{ background: #eaf3ef; color: var(--accent); }}
    nav a span {{ color: var(--accent); font-variant-numeric: tabular-nums; }}
    main {{ min-width: 0; }}
    .step {{ margin-bottom: 20px; padding: 24px; background: var(--paper); border: 1px solid var(--line); border-radius: 12px; scroll-margin-top: 18px; }}
    .step-heading {{ display: flex; align-items: baseline; gap: 12px; }}
    .step-heading h2 {{ margin: 0; font-size: 22px; line-height: 1.35; }}
    .step-number {{ flex: none; color: var(--accent); font-size: 13px; font-weight: 700; }}
    .explanation {{ margin: 12px 0; white-space: pre-wrap; }}
    .location {{ margin: 12px 0 8px; color: var(--muted); font-size: 14px; }}
    .location code {{ color: var(--ink); }}
    pre {{ overflow: auto; margin: 0; padding: 17px; background: #12231f; color: #e1f0ea; border-radius: 8px; font: 13px/1.65 ui-monospace, SFMono-Regular, Consolas, monospace; tab-size: 4; }}
    .line-number {{ display: inline-block; width: 4.4em; margin-right: 12px; color: #86a49a; text-align: right; user-select: none; }}
    .stale {{ padding: 16px 18px; color: #713b04; background: #fff3d7; border: 1px solid #eacb82; border-radius: 8px; }}
    .stale p {{ margin: 5px 0 0; }}
    .file-history {{ margin-top: 20px; padding-top: 14px; border-top: 1px solid var(--line); }}
    .file-history h3 {{ margin: 0 0 8px; font-size: 17px; }}
    .history-count, .history-empty, .commit-author {{ color: var(--muted); font-size: 13px; }}
    .history-count {{ margin: 0 0 10px; }}
    .history-empty {{ margin: 6px 0; }}
    .history-commit {{ margin: 7px 0; border: 1px solid var(--line); border-radius: 8px; }}
    .history-commit summary {{ padding: 10px 12px; cursor: pointer; }}
    .history-commit summary code {{ color: var(--accent); }}
    .commit-date {{ color: var(--muted); font-variant-numeric: tabular-nums; }}
    .commit-author {{ margin: 0; padding: 0 12px 8px; }}
    .history-commit pre {{ margin: 0 8px 8px; max-height: 420px; }}
    .empty {{ padding: 22px; background: var(--paper); border: 1px solid var(--line); border-radius: 12px; }}
    footer {{ max-width: 1180px; margin: 0 auto; padding: 4px 24px 32px; color: var(--muted); font-size: 13px; }}
    @media (max-width: 760px) {{ .layout {{ grid-template-columns: 1fr; gap: 14px; margin-top: 14px; }} nav {{ position: static; }} .step {{ padding: 18px; }} }}
  </style>
</head>
<body>
  <header><h1>{_escape(title)}</h1><p>按步骤认识项目入口、核心概念与关键代码。</p></header>
  <div class="layout">
    <nav aria-label="步骤导航"><strong>阅读顺序</strong>{"".join(nav) if nav else "<span>暂无步骤</span>"}</nav>
    <main>{"".join(sections)}</main>
  </div>
  <footer>此页面包含导出时的源码摘录，可离线阅读。若步骤位置失效，请维护路线文件后重新导出。</footer>
</body>
</html>
"""
