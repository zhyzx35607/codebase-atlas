"""Render symbol-search results as JSON and self-contained HTML."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

_SCHEMA = "codebase-atlas.symbol-search.v1"
_KIND_LABELS = {
    "class": "类",
    "function": "函数",
    "method": "方法",
    "file": "文件",
    "config": "配置项",
    "route": "路由",
    "type": "类型",
}


def render_json(report: dict[str, Any]) -> str:
    """Render a versioned report without discarding result metadata."""
    payload = {"schema": _SCHEMA, "data": report}
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def _positive_line(value: object, default: int = 1) -> int:
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        return default


def _source_href(path: str, line: int, source_root: Path | None) -> str | None:
    if source_root is None or not path:
        return None
    try:
        target = (source_root / path).resolve()
        target.relative_to(source_root)
    except (OSError, RuntimeError, ValueError):
        return None
    return target.as_uri() + f"#L{line}"


def _source_lines(result: dict[str, Any]) -> tuple[int, list[str]]:
    context = result.get("context")
    source = (
        context
        if isinstance(context, str)
        else result.get("source") or result.get("snippet") or ""
    )
    line = _positive_line(result.get("line"))
    start = _positive_line(
        result.get("context_start_line", result.get("source_line")), line
    )
    return start, str(source).splitlines()


def _line_targets(results: list[dict[str, Any]]) -> dict[tuple[str, int], str]:
    targets = {}
    for number, result in enumerate(results, start=1):
        path = str(result.get("path") or "")
        start, source_lines = _source_lines(result)
        for line in range(start, start + len(source_lines)):
            targets.setdefault((path, line), f"result-{number}-L{line}")
    return targets


def _render_related(
    result: dict[str, Any],
    source_root: Path | None,
    targets: dict[tuple[str, int], str],
) -> str:
    related = result.get("related_symbols") or []
    rows = []
    for symbol in related:
        path = str(symbol.get("path") or result.get("path") or "")
        line = _positive_line(symbol.get("line", symbol.get("lineno")))
        name = str(
            symbol.get("qualname")
            or symbol.get("name")
            or symbol.get("id")
            or "未命名符号"
        )
        kind = str(symbol.get("kind") or "symbol")
        label = str(symbol.get("type") or _KIND_LABELS.get(kind, kind))
        text = f"{html.escape(label)} · {html.escape(name)}"
        location = html.escape(f"{path}:{line}")
        target = targets.get((path, line))
        href = f"#{target}" if target else _source_href(path, line, source_root)
        content = f"<span>{text}</span><small>{location}</small>"
        if href:
            content = f'<a href="{html.escape(href, quote=True)}">{content}</a>'
        rows.append(f"<li>{content}</li>")
    if not rows:
        return ""
    return (
        '<aside class="related"><h3>相关符号</h3><ul>' + "".join(rows) + "</ul></aside>"
    )


def _render_result(
    result: dict[str, Any],
    number: int,
    source_root: Path | None,
    targets: dict[tuple[str, int], str],
) -> tuple[str, str]:
    identifier = f"result-{number}"
    path = str(result.get("path") or "")
    line = _positive_line(result.get("line"))
    qualname = str(result.get("qualname") or result.get("name") or "未命名符号")
    kind = str(result.get("kind") or "symbol")
    label = str(result.get("type") or _KIND_LABELS.get(kind, kind))
    source_start, source_lines = _source_lines(result)
    location = f"{path}:{line}"
    target = (
        f"{identifier}-L{line}"
        if source_start <= line < source_start + len(source_lines)
        else identifier
    )
    safe_qualname = html.escape(qualname)
    safe_location = html.escape(location)
    rows = "".join(
        f'<span class="source-line{" matched" if source_line == line else ""}" '
        f'id="{identifier}-L{source_line}">'
        f'<a class="line-number" href="#{identifier}-L{source_line}" '
        f'aria-label="第 {source_line} 行">{source_line}</a>'
        f"<code>{html.escape(source_text)}</code></span>"
        for source_line, source_text in enumerate(source_lines, start=source_start)
    )
    if rows:
        snippet = (
            f'<pre class="source" aria-label="{safe_location} 源码片段">{rows}</pre>'
        )
    else:
        snippet = '<p class="empty">索引未包含可显示的源码片段。</p>'

    source_href = _source_href(path, line, source_root)
    external_link = (
        f'<a class="source-link" href="{html.escape(source_href, quote=True)}">打开本机源码</a>'
        if source_href
        else ""
    )
    metadata = []
    for field, title in (
        ("language", "语言"),
        ("module", "模块"),
        ("id", "符号 ID"),
        ("score", "匹配分数"),
    ):
        value = result.get(field)
        if value is not None and value != "":
            metadata.append(f"<dt>{title}</dt><dd>{html.escape(str(value))}</dd>")
    details = f'<dl class="metadata">{"".join(metadata)}</dl>' if metadata else ""
    related = _render_related(result, source_root, targets)
    card = (
        f'<article class="result" id="{identifier}">'
        '<header class="result-heading">'
        f'<div><span class="kind">{html.escape(label)}</span>'
        f"<h2>{safe_qualname}</h2></div>"
        f'<a class="location" href="#{target}">{safe_location}</a>'
        f"{external_link}</header>{details}{snippet}{related}</article>"
    )
    navigation = (
        f'<li><a href="#{target}"><span>{safe_qualname}</span>'
        f"<small>{safe_location}</small></a></li>"
    )
    return card, navigation


def render_html(
    report: dict[str, Any], *, source_root: str | Path | None = None
) -> str:
    """Render offline source excerpts with working in-page line navigation.

    ``source_root`` optionally enables links to the original local files.
    Source text and numbered anchors remain embedded in the report, so reading
    and line navigation do not depend on a server or the source files existing.
    """
    root = Path(source_root).expanduser().resolve() if source_root is not None else None
    results = report.get("results") or []
    targets = _line_targets(results)
    cards = []
    navigation = []
    for number, result in enumerate(results, start=1):
        card, link = _render_result(result, number, root, targets)
        cards.append(card)
        navigation.append(link)

    query = html.escape(str(report.get("query") or ""))
    kind = str(report.get("kind") or "")
    kind_label = html.escape(_KIND_LABELS.get(kind, kind) or "全部类型")
    filters = []
    for field, title in (("mode", "模式"), ("path", "路径筛选"), ("language", "语言")):
        value = report.get(field)
        if value is not None and value != "":
            filters.append(f"{title}：{html.escape(str(value))}")
    if report.get("context") is not None:
        filters.append(f"上下文：前后各 {html.escape(str(report['context']))} 行")
    filter_summary = f'<p class="muted">{" · ".join(filters)}</p>' if filters else ""
    count = len(cards)
    content = "".join(cards)
    if not cards:
        content = f'<p class="empty">没有找到与“{query}”匹配的符号或文件。</p>'
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>符号搜索：{query} — Codebase Atlas</title>
<style>
:root {{ color-scheme: light; --ink: #1d2b3d; --muted: #627186; --line: #dbe3ed; --accent: #205da8; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; color: var(--ink); background: #f3f6fa; font: 15px/1.6 system-ui, -apple-system, "Segoe UI", sans-serif; }}
main {{ max-width: 1280px; margin: auto; padding: 32px 22px 60px; }}
.page-heading h1 {{ margin: 0 0 8px; font-size: 30px; }}
.page-heading p {{ margin: 4px 0; overflow-wrap: anywhere; }}
.muted {{ color: var(--muted); }}
.layout {{ display: grid; grid-template-columns: minmax(180px, 250px) minmax(0, 1fr); gap: 20px; margin-top: 24px; align-items: start; }}
nav {{ position: sticky; top: 16px; max-height: calc(100vh - 32px); padding: 16px; overflow: auto; border: 1px solid var(--line); border-radius: 10px; background: #fff; }}
nav h2 {{ margin: 0 0 12px; font-size: 15px; }}
nav ul {{ margin: 0; padding: 0; list-style: none; }}
nav li + li {{ border-top: 1px solid #edf1f6; }}
nav a {{ display: block; padding: 9px 0; overflow-wrap: anywhere; text-decoration: none; }}
nav small {{ display: block; color: var(--muted); }}
a {{ color: var(--accent); text-underline-offset: 3px; }}
a:focus-visible {{ outline: 3px solid #82b6ef; outline-offset: 3px; }}
.results {{ min-width: 0; }}
.result {{ margin: 0 0 18px; overflow: hidden; border: 1px solid var(--line); border-radius: 10px; background: #fff; scroll-margin-top: 16px; }}
.result:target {{ border-color: #5293dd; box-shadow: 0 0 0 2px #c8dff8; }}
.result-heading {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px 18px; padding: 16px 18px; }}
.result-heading > div {{ display: flex; flex-wrap: wrap; align-items: center; gap: 10px; width: 100%; }}
.result-heading h2 {{ margin: 0; font-size: 18px; overflow-wrap: anywhere; }}
.kind {{ padding: 2px 8px; border-radius: 4px; background: #eaf2fc; color: #295e9d; font-size: 12px; }}
.location, .source-link {{ font-size: 13px; overflow-wrap: anywhere; }}
.source-link {{ margin-left: auto; }}
.metadata {{ display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 4px 12px; margin: 0; padding: 0 18px 14px; font-size: 12px; }}
.metadata dt {{ color: var(--muted); }}
.metadata dd {{ margin: 0; overflow-wrap: anywhere; }}
.source {{ margin: 0; padding: 10px 0; overflow: auto; border-top: 1px solid var(--line); background: #182333; color: #e8edf5; font: 13px/1.7 ui-monospace, SFMono-Regular, Consolas, monospace; }}
.source-line {{ display: flex; min-width: max-content; min-height: 22px; padding-right: 18px; scroll-margin-top: 18px; }}
.source-line.matched, .source-line:target {{ background: #5b4921; box-shadow: inset 3px 0 #f6c55c; }}
.line-number {{ flex: none; width: 64px; padding: 0 14px 0 8px; color: #94a5bc; text-align: right; text-decoration: none; user-select: none; }}
.source code {{ font: inherit; white-space: pre; }}
.related {{ padding: 12px 18px; border-top: 1px solid var(--line); }}
.related h3 {{ margin: 0 0 8px; font-size: 13px; }}
.related ul {{ margin: 0; padding-left: 20px; font-size: 13px; }}
.related a {{ text-decoration: none; }}
.related small {{ margin-left: 12px; color: var(--muted); overflow-wrap: anywhere; }}
.empty {{ margin: 0; padding: 14px 18px; }}
.empty {{ color: var(--muted); background: #fff; border-radius: 8px; }}
footer {{ margin-top: 20px; color: var(--muted); font-size: 12px; }}
@media (max-width: 760px) {{ main {{ padding: 22px 12px 40px; }} .layout {{ grid-template-columns: minmax(0, 1fr); gap: 14px; }} nav {{ position: static; max-height: 220px; }} .result-heading {{ padding: 14px; }} .source-link {{ margin-left: 0; }} .source {{ font-size: 12px; }} .line-number {{ width: 50px; }} }}
</style>
</head>
<body>
<main>
<header class="page-heading"><h1>符号搜索</h1><p>搜索词：<strong>{query}</strong> · 类型：{kind_label} · 匹配结果：{count}</p>
{filter_summary}<p class="muted">点击路径或行号可定位到内嵌源码片段；报告可直接离线打开，无需启动服务。</p></header>
<div class="layout"><nav aria-label="匹配结果导航"><h2>匹配结果（{count}）</h2><ul>{"".join(navigation)}</ul></nav>
<section class="results" aria-label="搜索结果">{content}</section></div>
<footer>Codebase Atlas · 源码来自索引快照，可能与当前工作区不同。打开本机源码的链接仅在源文件仍位于原路径时可用。</footer>
</main>
</body>
</html>
"""


__all__ = ["render_html", "render_json"]
