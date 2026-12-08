"""FastAPI 路由地图的终端与离线 HTML 展示。"""

from __future__ import annotations

import html
import json
import re
from typing import Any


def _location(item: dict[str, Any]) -> str:
    return f"{item.get('source_path', '')}:{item.get('lineno', '')}"


def render_text(report: dict[str, Any]) -> str:
    """返回包含完整路径、标签和待确认项的终端列表。"""
    routes = report.get("routes", [])
    pending = report.get("pending", [])
    lines = [f"FastAPI 接口地图：{len(routes)} 个接口，{len(pending)} 项待确认"]
    for route in routes:
        methods = ", ".join(route.get("methods", []))
        tags = "、".join(route.get("tags", [])) or "无"
        lines.append(
            f"{methods:<12} {route.get('path', '')}  "
            f"{route.get('handler_name', '')}  {_location(route)}"
        )
        lines.append(
            f"             分组：{route.get('group') or '未分组'}；标签：{tags}"
        )
    if not routes:
        lines.append("未发现可静态确认的 FastAPI 接口。")
    if pending:
        lines.extend(["", "待确认（地址未经静态确认）："])
        for item in pending:
            handler = item.get("handler_name") or "挂载或声明"
            lines.append(f"- {_location(item)}  {handler}：{item.get('reason', '')}")
            if item.get("expression"):
                lines.append(f"  表达式：{item['expression']}")
    return "\n".join(lines) + "\n"


def render_markdown(report: dict[str, Any]) -> str:
    """返回适合保存或粘贴的 Markdown 表格。"""

    def cell(value: Any) -> str:
        return str(value).replace("|", "\\|").replace("\n", " ")

    lines = [
        "# FastAPI 接口地图",
        "",
        "| 方法 | 完整路径 | 处理函数 | 源码位置 | 分组 | 标签 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for route in report.get("routes", []):
        values = [
            ", ".join(route.get("methods", [])),
            route.get("path", ""),
            route.get("handler_name", ""),
            _location(route),
            route.get("group") or "未分组",
            "、".join(route.get("tags", [])) or "无",
        ]
        lines.append("| " + " | ".join(cell(value) for value in values) + " |")
    pending = report.get("pending", [])
    if pending:
        lines.extend(["", "## 待确认", ""])
        for item in pending:
            lines.append(
                f"- {cell(_location(item))}：{cell(item.get('reason', ''))}"
                f"；表达式：{cell(item.get('expression', ''))}"
            )
    return "\n".join(lines) + "\n"


def render_html(report: dict[str, Any]) -> str:
    """生成内嵌完整源码、筛选控件和行号锚点的单文件报告。"""
    routes = report.get("routes", [])
    pending = report.get("pending", [])
    sources = report.get("sources", {})
    files = {path: f"source-{number}" for number, path in enumerate(sorted(sources))}

    def escape(value: Any) -> str:
        return html.escape(str(value), quote=True)

    def source_link(item: dict[str, Any]) -> str:
        file_id = files.get(item.get("source_path"))
        label = escape(_location(item))
        if file_id:
            return (
                f'<a class="source-link" href="#{file_id}-L{escape(item.get("lineno", 1))}">'
                f"{label}</a>"
            )
        return label

    def badges(values: list[str], kind: str) -> str:
        return (
            " ".join(
                f'<span class="badge {kind}">{escape(value)}</span>' for value in values
            )
            or '<span class="muted">—</span>'
        )

    def row_attributes(item: dict[str, Any], kind: str) -> str:
        searchable = " ".join(
            str(item.get(key) or "")
            for key in (
                "path",
                "handler_name",
                "source_path",
                "group",
                "reason",
                "expression",
            )
        )
        searchable += " " + " ".join(item.get("tags", []) + item.get("methods", []))
        return (
            f'class="report-row" data-kind="{kind}" '
            f'data-search="{escape(searchable)}" '
            f'data-methods="{escape(json.dumps(item.get("methods", [])))}" '
            f'data-tags="{escape(json.dumps(item.get("tags", [])))}" '
            f'data-group="{escape(item.get("group") or "未分组")}"'
        )

    route_rows = []
    for item in routes:
        route_rows.append(
            f"<tr {row_attributes(item, 'route')}>"
            f"<td>{badges(item.get('methods', []), 'method')}</td>"
            f'<td><code class="route-path">{escape(item.get("path", ""))}</code></td>'
            f"<td><code>{escape(item.get('handler_name', ''))}</code>"
            f'<div class="location">{source_link(item)}</div></td>'
            f'<td class="group">{escape(item.get("group") or "未分组")}</td>'
            f"<td>{badges(item.get('tags', []), 'tag')}</td></tr>"
        )
    pending_rows = []
    for item in pending:
        handler = item.get("handler_name") or "挂载或声明"
        pending_rows.append(
            f"<tr {row_attributes(item, 'pending')}>"
            f"<td><strong>{escape(item.get('reason', '待人工确认'))}</strong>"
            f'<div class="expression"><code>{escape(item.get("expression", ""))}</code></div></td>'
            f'<td><code>{escape(handler)}</code><div class="location">{source_link(item)}</div></td>'
            f"<td>{badges(item.get('methods', []), 'method')}</td>"
            f'<td class="group">{escape(item.get("group") or "未分组")}</td>'
            f"<td>{badges(item.get('tags', []), 'tag')}</td></tr>"
        )
    all_items = routes + pending

    def options(values: set[str]) -> str:
        return "".join(
            f'<option value="{escape(value)}">{escape(value)}</option>'
            for value in sorted(values)
        )

    method_options = options(
        {method for item in all_items for method in item.get("methods", [])}
    )
    group_options = options({item.get("group") or "未分组" for item in all_items})
    tag_options = options({tag for item in all_items for tag in item.get("tags", [])})
    source_sections = []
    for path, source in sorted(sources.items()):
        file_id = files[path]
        source_lines = []
        for number, line in enumerate(source.splitlines(), 1):
            line_id = f"{file_id}-L{number}"
            source_lines.append(
                f'<span class="source-line" id="{line_id}">'
                f'<a class="line-number" href="#{line_id}" aria-label="第 {number} 行">'
                f"{number}</a><span>{escape(line)}</span></span>"
            )
        source_sections.append(
            f'<article class="source-file" id="{file_id}"><h3>{escape(path)}</h3>'
            f"<pre><code>{''.join(source_lines)}</code></pre></article>"
        )
    replacements = {
        "ROUTE_COUNT": str(len(routes)),
        "PENDING_COUNT": str(len(pending)),
        "METHOD_OPTIONS": method_options,
        "GROUP_OPTIONS": group_options,
        "TAG_OPTIONS": tag_options,
        "ROUTE_ROWS": "".join(route_rows),
        "PENDING_ROWS": "".join(pending_rows),
        "SOURCE_SECTIONS": "".join(source_sections),
    }
    return re.sub(
        r"__(ROUTE_COUNT|PENDING_COUNT|METHOD_OPTIONS|GROUP_OPTIONS|TAG_OPTIONS|ROUTE_ROWS|PENDING_ROWS|SOURCE_SECTIONS)__",
        lambda match: replacements[match.group(1)],
        _PAGE,
    )


_PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>FastAPI 接口地图 · Codebase Atlas</title>
<style>
:root{color-scheme:light;--ink:#172c38;--muted:#61737c;--border:#dbe4e7;--accent:#006e66}
*{box-sizing:border-box}body{margin:0;background:#f3f6f6;color:var(--ink);font:15px/1.6 system-ui,sans-serif}
header{background:#17333e;color:#f6faf9;padding:40px max(24px,calc((100vw - 1280px)/2));border-bottom:5px solid #61c2ad}
.brand{font-size:12px;letter-spacing:.13em;color:#a9dcd1}h1{font-size:32px;margin:8px 0}header p{max-width:780px;margin:8px 0;color:#c5d8dc}
main{max-width:1328px;margin:auto;padding:24px}.summary{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:22px}
.stat{background:white;border:1px solid var(--border);padding:12px 20px;border-radius:8px}.stat strong{font-size:25px;margin-right:7px}.stat.pending{color:#805311}
.filters{display:flex;align-items:end;gap:12px;flex-wrap:wrap;background:white;padding:18px;border:1px solid var(--border);border-radius:8px}
label{display:flex;flex-direction:column;gap:5px;font-size:13px;color:var(--muted)}.search{flex:1;min-width:240px}
input,select,button{font:inherit;color:var(--ink);background:white;border:1px solid #b8c9ce;border-radius:5px;padding:9px 11px;min-height:43px}
input:focus,select:focus,button:focus-visible,a:focus-visible{outline:3px solid #61c2ad;outline-offset:2px}select{max-width:300px}
button{cursor:pointer}button:hover{background:#e9f5f1}.filter-status{color:var(--muted);font-size:13px;margin:10px 0 20px}
h2{font-size:20px;margin:27px 0 12px}h2 span{font-weight:400;font-size:14px;color:var(--muted);margin-left:10px}
.table-wrap{overflow-x:auto;border:1px solid var(--border);background:white;border-radius:8px}table{border-collapse:collapse;width:100%;text-align:left}
th{background:#eaf0f1;font-weight:600;color:#4b616c;font-size:12px;white-space:nowrap}th,td{padding:13px 16px;border-bottom:1px solid var(--border);vertical-align:top}tr:last-child td{border-bottom:0}
tbody tr:hover{background:#f7fbfa}code{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:13px}.route-path{font-weight:600;color:#075e58;white-space:nowrap}
.badge{display:inline-block;border-radius:4px;font-size:11px;font-weight:600;padding:3px 7px;margin:0 3px 3px 0;white-space:nowrap}.method{background:#dbf1e9;color:#135c46}.tag{background:#edf0fa;color:#465b89}
.group{font-size:12px;overflow-wrap:anywhere;max-width:250px}.location{margin-top:5px;font-size:12px}.source-link{color:var(--accent);text-decoration:underline;text-underline-offset:3px}
.muted{color:var(--muted)}.expression{margin-top:5px;color:#805311;overflow-wrap:anywhere}.pending-note{color:var(--muted);margin:0 0 12px}.empty{color:var(--muted);padding:15px 0}.empty[hidden],[hidden]{display:none!important}
.source-file{margin:16px 0;border:1px solid var(--border);background:white;border-radius:8px;overflow:hidden}.source-file h3{font:600 13px ui-monospace,monospace;margin:0;padding:13px 16px;background:#eaf0f1;overflow-wrap:anywhere}
pre{overflow:auto;margin:0;padding:12px 0 18px;font:13px/1.8 ui-monospace,SFMono-Regular,Consolas,monospace;tab-size:4}pre code{font:inherit}.source-line{display:block;min-height:1.8em;padding-right:24px;scroll-margin-top:24px;white-space:pre}
.source-line:target{background:#fff0ba;outline:2px solid #e4be56;outline-offset:-2px}.line-number{display:inline-block;width:64px;padding-right:18px;text-align:right;color:#81929a;text-decoration:none;user-select:none}
footer{max-width:1280px;margin:20px auto 40px;padding:0 24px;font-size:12px;color:var(--muted)}footer a{color:var(--accent)}
@media(max-width:650px){header{padding:26px 20px}h1{font-size:26px}main{padding:18px}th,td{padding:10px}.filters{padding:12px}.filters label{flex:1;min-width:130px}select{width:100%}.search{flex-basis:100%!important}.stat{padding:8px 12px}}
</style>
</head>
<body id="top">
<header><div class="brand">CODEBASE ATLAS / FASTAPI</div><h1>接口地图</h1>
<p>按路径、方法和路由分组快速定位接口。点击文件行号，直接查看本报告中保存的处理函数源码。</p></header>
<main>
<div class="summary"><div class="stat"><strong>__ROUTE_COUNT__</strong>个静态接口</div><div class="stat pending"><strong>__PENDING_COUNT__</strong>项待确认</div></div>
<div class="filters" role="search" aria-label="筛选接口">
<label class="search">搜索<input id="search" type="search" placeholder="路径、函数、文件、标签或待确认原因" autocomplete="off"></label>
<label>请求方法<select id="method"><option value="">全部方法</option>__METHOD_OPTIONS__</select></label>
<label>路由分组<select id="group"><option value="">全部分组</option>__GROUP_OPTIONS__</select></label>
<label>标签<select id="tag"><option value="">全部标签</option>__TAG_OPTIONS__</select></label>
<button id="reset" type="button">清除筛选</button></div>
<p id="filter-status" class="filter-status" role="status" aria-live="polite">显示 __ROUTE_COUNT__ 个接口 · __PENDING_COUNT__ 项待确认</p>
<noscript><p>启用 JavaScript 后可使用筛选；接口列表与源码链接可直接浏览。</p></noscript>
<section aria-labelledby="routes-title"><h2 id="routes-title">接口列表<span>地址已静态确认</span></h2>
<div class="table-wrap"><table><thead><tr><th scope="col">方法</th><th scope="col">完整路径</th><th scope="col">处理函数 / 源码位置</th><th scope="col">路由分组</th><th scope="col">可见标签</th></tr></thead>
<tbody id="route-rows">__ROUTE_ROWS__</tbody></table></div><p class="empty" id="routes-empty" hidden>没有符合筛选条件的接口。</p></section>
<section aria-labelledby="pending-title"><h2 id="pending-title">待确认项<span>__PENDING_COUNT__ 项</span></h2>
<p class="pending-note">动态表达式、未解析的别名或挂载保留在这里，供人工核对接口地址。</p>
<div class="table-wrap"><table><thead><tr><th scope="col">原因 / 原始表达式</th><th scope="col">函数 / 源码位置</th><th scope="col">方法</th><th scope="col">路由分组</th><th scope="col">可见标签</th></tr></thead>
<tbody id="pending-rows">__PENDING_ROWS__</tbody></table></div><p class="empty" id="pending-empty" hidden>没有符合筛选条件的待确认项。</p></section>
<section aria-labelledby="source-title"><h2 id="source-title">源码<span>扫描时的完整文件；点击行号可复制定位链接</span></h2>__SOURCE_SECTIONS__</section>
</main>
<footer>静态分析无需启动业务服务。本报告可离线搜索和浏览；修改源码后请重新扫描。<a href="#top">返回顶部</a></footer>
<script>
const search = document.getElementById('search');
const method = document.getElementById('method');
const group = document.getElementById('group');
const tag = document.getElementById('tag');
const rows = Array.from(document.querySelectorAll('.report-row'));
function filter() {
  const terms = search.value.trim().toLocaleLowerCase().split(/\\s+/).filter(Boolean);
  const counts = {route: 0, pending: 0};
  for (const row of rows) {
    const text = row.dataset.search.toLocaleLowerCase();
    const visible = terms.every(term => text.includes(term)) &&
      (!method.value || JSON.parse(row.dataset.methods).includes(method.value)) &&
      (!group.value || row.dataset.group === group.value) &&
      (!tag.value || JSON.parse(row.dataset.tags).includes(tag.value));
    row.hidden = !visible;
    if (visible) counts[row.dataset.kind]++;
  }
  document.getElementById('filter-status').textContent = `显示 ${counts.route} 个接口 · ${counts.pending} 项待确认`;
  document.getElementById('routes-empty').hidden = counts.route !== 0;
  document.getElementById('pending-empty').hidden = counts.pending !== 0;
}
search.addEventListener('input', filter);
for (const control of [method, group, tag]) control.addEventListener('change', filter);
document.getElementById('reset').addEventListener('click', () => {
  for (const control of [search, method, group, tag]) control.value = '';
  filter();
  search.focus();
});
filter();
</script>
</body>
</html>
"""
