"""Chinese terminal and offline HTML reports for FastAPI route maps."""

from __future__ import annotations

import hashlib
import html
import json
from collections import defaultdict
from typing import Any


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def _tags(route: dict[str, Any]) -> str:
    tags = route.get("tags", [])
    return "、".join(str(tag) for tag in tags) if tags else "—"


def _group(route: dict[str, Any]) -> str:
    return str(route.get("group") or "—")


def _path(route: dict[str, Any]) -> str:
    if route.get("resolved") and route.get("path") is not None:
        return str(route["path"])
    expression = route.get("path_expression")
    return f"待确认（{expression}）" if expression else "待确认（路径无法静态解析）"


def render_terminal(report: dict[str, Any]) -> str:
    """Render a concise Chinese interface list and unresolved items."""
    routes = report.get("routes", [])
    lines = [f"接口地图：{report.get('project', '项目')}", ""]
    if routes:
        for route in routes:
            methods = ", ".join(route.get("methods", [])) or "未知方法"
            location = f"{route.get('source_path', '?')}:{route.get('lineno', '?')}"
            lines.append(f"{methods:<18} {_path(route)}")
            lines.append(
                f"  处理函数：{route.get('handler_name', '?')}  |  源码：{location}"
            )
            lines.append(f"  分组：{_group(route)}  |  标签：{_tags(route)}")
            if not route.get("resolved") or route.get("methods_dynamic"):
                lines.append("  状态：待确认，请对照源码确认路径或 HTTP 方法")
    else:
        lines.append("没有发现可识别的路由声明。")

    pending = report.get("pending", [])
    if pending:
        lines.extend(["", f"待确认项（{len(pending)}）："])
        for item in pending:
            location = f"{item.get('source_path', '?')}:{item.get('lineno', '?')}"
            expression = item.get("expression")
            detail = f"（{expression}）" if expression else ""
            lines.append(f"- {location}：{item.get('reason', '无法静态确认')}{detail}")
    return "\n".join(lines).rstrip() + "\n"


def render_markdown(report: dict[str, Any]) -> str:
    """Render the route map as a portable Chinese Markdown table."""
    lines = [f"# 接口地图：{report.get('project', '项目')}", ""]
    routes = report.get("routes", [])
    if routes:
        lines.extend(
            [
                "| 方法 | 完整路径 | 处理函数 | 源码位置 | 分组 | 标签 |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        for route in routes:
            values = (
                ", ".join(route.get("methods", [])) or "未知方法",
                _path(route),
                str(route.get("handler_name", "?")),
                f"{route.get('source_path', '?')}:{route.get('lineno', '?')}",
                _group(route),
                _tags(route),
            )
            cells = [value.replace("|", "\\|").replace("\n", " ") for value in values]
            lines.append("| " + " | ".join(cells) + " |")
    else:
        lines.append("没有发现可识别的路由声明。")

    pending = report.get("pending", [])
    if pending:
        lines.extend(["", f"## 待确认项（{len(pending)}）", ""])
        for item in pending:
            location = f"{item.get('source_path', '?')}:{item.get('lineno', '?')}"
            expression = item.get("expression")
            detail = f"（`{expression}`）" if expression else ""
            lines.append(
                f"- `{location}`：{item.get('reason', '无法静态确认')}{detail}"
            )
    return "\n".join(lines).rstrip() + "\n"


def _source_id(path: str, line: int) -> str:
    digest = hashlib.sha256(path.encode("utf-8")).hexdigest()[:12]
    return f"source-{digest}-{line}"


def _source_link(path: str, line: int) -> str:
    anchor = _source_id(path, line)
    return (
        f'<a class="source-link" data-source-link href="#{anchor}" '
        f'aria-label="查看 {_escape(path)} 第 {line} 行源码">'
        f"{_escape(path)}:{line}</a>"
    )


def render_html(report: dict[str, Any]) -> str:
    """Render a self-contained, searchable HTML report with source navigation."""
    routes = report.get("routes", [])
    pending = report.get("pending", [])
    sources = report.get("sources", {})
    methods = sorted({m for route in routes for m in route.get("methods", [])})
    tags = sorted({tag for route in routes for tag in route.get("tags", [])})
    groups = sorted({route.get("group") for route in routes if route.get("group")})
    source_lines: dict[str, set[int]] = defaultdict(set)
    for route in routes:
        path = route.get("source_path")
        if path and route.get("lineno"):
            source_lines[path].add(int(route["lineno"]))
    for item in pending:
        path = item.get("source_path")
        if path and item.get("lineno"):
            source_lines[path].add(int(item["lineno"]))

    def options(values: list[str]) -> str:
        return "".join(
            f'<option value="{_escape(value)}">{_escape(value)}</option>'
            for value in values
        )

    route_rows: list[str] = []
    for route in routes:
        route_methods = route.get("methods", [])
        methods_text = ", ".join(route_methods) or "未知方法"
        source_path = str(route.get("source_path", ""))
        line = int(route.get("lineno", 1))
        path_text = _path(route)
        group_text = _group(route)
        tags_text = _tags(route)
        handler_text = str(route.get("handler_name", "?"))
        haystack = " ".join(
            [
                methods_text,
                path_text,
                handler_text,
                str(route.get("handler", "")),
                group_text,
                tags_text,
                source_path,
            ]
        ).casefold()
        route_pending = not route.get("resolved") or route.get("methods_dynamic")
        status = "待确认" if route_pending else "已解析"
        pending_badge = (
            '<span class="badge pending">待确认</span>' if route_pending else ""
        )
        tags_json = json.dumps(route.get("tags", []), ensure_ascii=False)
        route_rows.append(
            "<tr data-route-row "
            f'data-methods="{_escape(" ".join(route_methods))}" '
            f'data-tags="{_escape(tags_json)}" '
            f'data-group="{_escape(route.get("group") or "")}" '
            f'data-search="{_escape(haystack)}">'
            f'<td><span class="method-list">{_escape(methods_text)}</span></td>'
            f'<td><code class="route-path">{_escape(path_text)}</code>'
            f"{pending_badge}</td>"
            f"<td>{_escape(handler_text)}</td>"
            f"<td>{_source_link(source_path, line)}</td>"
            f"<td>{_escape(group_text)}</td>"
            f"<td>{_escape(tags_text)}</td>"
            f"<td>{status}</td></tr>"
        )
    route_body = "\n".join(route_rows) or (
        '<tr><td colspan="7">没有发现可识别的路由声明。</td></tr>'
    )

    pending_items = []
    for item in pending:
        source_path = str(item.get("source_path", ""))
        line = int(item.get("lineno", 1))
        expression = item.get("expression")
        detail = f"<code>{_escape(expression)}</code>" if expression else ""
        pending_items.append(
            '<li class="pending-item"><span class="badge pending">待确认</span> '
            f"{_escape(item.get('reason', '无法静态确认'))} {detail} "
            f"{_source_link(source_path, line)}</li>"
        )
    pending_html = "\n".join(pending_items) or "<li>没有待确认项。</li>"

    rendered_sources = []
    for path in sorted(source_lines):
        source = sources.get(path)
        if source is None:
            continue
        code_lines = str(source).splitlines()
        rendered_lines = []
        for number, code in enumerate(code_lines, start=1):
            anchor = _source_id(path, number) if number in source_lines[path] else ""
            target = f' id="{anchor}"' if anchor else ""
            focus = " source-target" if anchor else ""
            rendered_lines.append(
                f'<span class="code-line{focus}"{target}>'
                f'<span class="line-number" aria-hidden="true">{number:4}</span> '
                f'<span class="line-text">{_escape(code)}</span></span>'
            )
        rendered_sources.append(
            f'<details class="source-file" id="file-{_source_id(path, 1)}">'
            f"<summary>{_escape(path)}</summary><pre><code>"
            + "\n".join(rendered_lines)
            + "</code></pre></details>"
        )

    title = f"接口地图：{report.get('project', '项目')}"
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_escape(title)}</title>
<style>
:root {{ color-scheme: light; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; color: #202b3c; background: #f4f6fa; }}
body {{ margin: 0; }}
main {{ max-width: 1280px; margin: 0 auto; padding: 28px 22px 56px; }}
h1, h2 {{ margin: 0 0 14px; }}
.intro {{ color: #56647a; margin: 0 0 22px; }}
.panel {{ background: white; border: 1px solid #dce2ec; border-radius: 10px; padding: 18px; margin: 16px 0; box-shadow: 0 2px 8px #26364b0b; }}
.filters {{ display: grid; grid-template-columns: minmax(220px, 2fr) repeat(3, minmax(140px, 1fr)); gap: 12px; }}
label {{ display: grid; gap: 5px; font-size: .9rem; font-weight: 600; }}
input, select {{ border: 1px solid #bbc6d6; border-radius: 6px; padding: 9px 10px; font: inherit; background: white; color: inherit; }}
input:focus, select:focus, a:focus {{ outline: 3px solid #9ac2ff; outline-offset: 2px; }}
.table-wrap {{ overflow-x: auto; }}
table {{ width: 100%; border-collapse: collapse; margin-top: 14px; font-size: .94rem; }}
th, td {{ border-bottom: 1px solid #e6eaf0; padding: 10px 9px; text-align: left; vertical-align: top; }}
th {{ color: #4d5b70; font-size: .86rem; white-space: nowrap; }}
tbody tr:hover {{ background: #f7f9fc; }}
.method-list {{ font-weight: 700; color: #174b83; }}
.route-path {{ overflow-wrap: anywhere; }}
.badge {{ display: inline-block; border-radius: 999px; padding: 2px 8px; font-size: .78rem; white-space: nowrap; }}
.pending {{ color: #7a3600; background: #fff0d2; }}
.pending-item {{ padding: 9px 0; line-height: 1.6; }}
a {{ color: #0759a5; }}
.source-file {{ border-top: 1px solid #e6eaf0; padding: 10px 0; }}
.source-file summary {{ cursor: pointer; font-weight: 600; }}
pre {{ overflow: auto; background: #111a29; color: #e3eaf4; border-radius: 7px; padding: 12px 0; font: 13px/1.65 ui-monospace, SFMono-Regular, Consolas, monospace; }}
.code-line {{ display: block; min-width: max-content; padding: 0 14px; scroll-margin-top: 14px; }}
.line-number {{ color: #7d8da5; user-select: none; }}
.line-text {{ white-space: pre; }}
.source-target {{ background: #344a35; }}
.source-target:target {{ background: #466a37; box-shadow: inset 3px 0 #a8db73; }}
.muted {{ color: #647187; }}
@media (max-width: 760px) {{ main {{ padding: 18px 12px 38px; }} .filters {{ grid-template-columns: 1fr 1fr; }} }}
@media (max-width: 480px) {{ .filters {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
<main>
<h1>{_escape(title)}</h1>
<p class="intro">静态扫描发现 {len(routes)} 条路由，{len(pending)} 项需要人工确认。动态表达式不会被当作实际路径。</p>
<section class="panel" aria-label="接口列表">
<div class="filters">
<label for="route-search">搜索路径、处理函数、标签或分组<input id="route-search" type="search" placeholder="例如：/api/items、items、catalog"></label>
<label for="method-filter">HTTP 方法<select id="method-filter"><option value="">全部方法</option>{options(methods)}</select></label>
<label for="tag-filter">标签<select id="tag-filter"><option value="">全部标签</option>{options(tags)}</select></label>
<label for="group-filter">路由分组<select id="group-filter"><option value="">全部分组</option>{options(groups)}</select></label>
</div>
<p id="route-count" class="muted" aria-live="polite">显示 {len(routes)} 条接口</p>
<div class="table-wrap"><table>
<thead><tr><th scope="col">方法</th><th scope="col">完整路径</th><th scope="col">处理函数</th><th scope="col">源码</th><th scope="col">分组</th><th scope="col">标签</th><th scope="col">状态</th></tr></thead>
<tbody id="route-list">{route_body}</tbody>
</table></div>
</section>
<section class="panel" aria-labelledby="pending-title"><h2 id="pending-title">待确认项</h2><p class="muted">以下路径、挂载或 HTTP 方法无法仅凭字面量确定，请对照业务代码确认。</p><ul>{pending_html}</ul></section>
<section class="panel" aria-labelledby="source-title"><h2 id="source-title">源码</h2><p class="muted">选择接口的源码行号可展开文件并定位到处理函数。</p>{"".join(rendered_sources) or "<p>没有可展示的源码。</p>"}</section>
</main>
<script>
(() => {{
  const rows = [...document.querySelectorAll('[data-route-row]')];
  const search = document.getElementById('route-search');
  const method = document.getElementById('method-filter');
  const tag = document.getElementById('tag-filter');
  const group = document.getElementById('group-filter');
  const count = document.getElementById('route-count');
  function update() {{
    const query = search.value.trim().toLocaleLowerCase();
    let visible = 0;
    for (const row of rows) {{
      const show = (!query || row.dataset.search.includes(query))
        && (!method.value || row.dataset.methods.split(' ').includes(method.value))
        && (!tag.value || JSON.parse(row.dataset.tags).includes(tag.value))
        && (!group.value || row.dataset.group === group.value);
      row.hidden = !show;
      if (show) visible += 1;
    }}
    count.textContent = `显示 ${{visible}} / ${{rows.length}} 条接口`;
  }}
  [search, method, tag, group].forEach(control => control.addEventListener('input', update));
  [method, tag, group].forEach(control => control.addEventListener('change', update));
  document.addEventListener('click', event => {{
    const link = event.target.closest('[data-source-link]');
    if (!link) return;
    const id = decodeURIComponent(link.hash.slice(1));
    const target = document.getElementById(id);
    const details = target && target.closest('details');
    if (!target || !details) return;
    details.open = true;
    setTimeout(() => {{
      target.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
      history.replaceState(null, '', `#${{encodeURIComponent(id)}}`);
    }}, 0);
  }});
}})();
</script>
</body>
</html>
"""
