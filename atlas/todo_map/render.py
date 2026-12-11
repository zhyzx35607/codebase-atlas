"""中文终端、JSON 与离线 HTML 待办报告。"""

from __future__ import annotations

import hashlib
import html
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any
from urllib.parse import quote


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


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


def render_terminal(
    report: dict[str, Any],
    source_root: str | Path | None = None,
    hyperlinks: bool = False,
) -> str:
    """输出按文件和类别排列的简体中文待办清单。"""
    items = report.get("items", [])
    lines = [f"待办标记：{report.get('project', '项目')}（{len(items)} 项）", ""]
    if not items:
        lines.append("没有发现待办标记。")
    else:
        current_path = None
        for item in items:
            path = str(item.get("source_path", "?"))
            line_number = item.get("lineno", "?")
            if path != current_path:
                if current_path is not None:
                    lines.append("")
                lines.append(path)
                current_path = path
            location = f"{path}:{line_number}"
            if hyperlinks and source_root is not None:
                source_path = (
                    Path(source_root).expanduser().resolve() / path
                ).resolve()
                destination = f"{source_path.as_uri()}#L{line_number}"
                location = f"\x1b]8;;{destination}\x1b\\{location}\x1b]8;;\x1b\\"
            lines.append(
                f"  {location} [{item.get('marker', '?')}] {item.get('text', '')}"
            )
    return "\n".join(lines).rstrip() + "\n"


def render_json(report: dict[str, Any]) -> str:
    """输出包含待办条目与源码片段的 JSON。"""
    return json.dumps(report, ensure_ascii=False, indent=2) + "\n"


def _markdown_cell(value: object) -> str:
    """将内容压成一行，避免待办文本拆开清单。"""
    return str(value).replace("\r", " ").replace("\n", " ")


def _markdown_fence(lines: list[str]) -> str:
    """返回能包住源码内容的反引号围栏，避免源码破坏 Markdown。"""
    longest = 0
    for line in lines:
        for run in re.findall(r"`+", line):
            longest = max(longest, len(run))
    return "`" * max(3, longest + 1)


def _markdown_code(value: object) -> str:
    text = _markdown_cell(value)
    fence = _markdown_fence([text])
    return f"{fence} {text} {fence}"


def _item_context(
    report: dict[str, Any], item: dict[str, Any]
) -> tuple[int, list[str]]:
    if "context" in item:
        return int(item.get("context_start", item["lineno"])), str(
            item["context"]
        ).splitlines()
    source_lines = str(
        report.get("sources", {}).get(item["source_path"], "")
    ).splitlines()
    start = max(1, int(item["lineno"]) - 2)
    return start, source_lines[start - 1 : int(item["lineno"]) + 2]


def render_markdown(report: dict[str, Any]) -> str:
    """导出可粘贴到 issue 或评审中的中文待办清单。"""
    items = report.get("items", [])
    lines = [
        f"# 待办清单：{_markdown_cell(report.get('project', '项目'))}",
        "",
        f"共 **{len(items)}** 项。源码位置使用项目相对路径，行号从 1 开始。",
        "",
    ]
    if not items:
        lines.append("没有发现待办标记。")
    for item in items:
        path = str(item["source_path"])
        number = int(item["lineno"])
        location = f"{path}:{number}".replace("[", "\\[").replace("]", "\\]")
        href = quote(path, safe="/") + f"#L{number}"
        lines.extend(
            [
                f"- [ ] {_markdown_code(item['marker'])} [{location}]({href}) — {_markdown_code(item['text'])}",
                "",
            ]
        )
        start, context = _item_context(report, item)
        if context:
            snippet = [
                f"{start + offset:>4} {'→ ' if start + offset == number else '  '}{code}"
                for offset, code in enumerate(context)
            ]
            fence = _markdown_fence(snippet)
            lines.extend(
                [f"  {fence}text", *(f"  {code}" for code in snippet), f"  {fence}", ""]
            )
    return "\n".join(lines).rstrip() + "\n"


def render_html(report: dict[str, Any]) -> str:
    """输出自包含 HTML，点击位置可展开并定位到内嵌源码行。"""
    items = report.get("items", [])
    sources = report.get("sources", {})
    markers = sorted({str(item.get("marker", "")) for item in items})
    paths = sorted({str(item.get("source_path", "")) for item in items})
    directories = sorted(
        {
            parent.as_posix()
            for path in paths
            for parent in Path(path).parents
            if parent != Path(".")
        }
    )
    source_lines: dict[str, set[int]] = defaultdict(set)
    for index, item in enumerate(items):
        path = str(item.get("source_path", ""))
        line = int(item.get("lineno", 1))
        if path and line > 0:
            source_lines[path].add(line)

    def options(values: list[str]) -> str:
        return "".join(
            f'<option value="{_escape(value)}">{_escape(value)}</option>'
            for value in values
        )

    rows = []
    for index, item in enumerate(items):
        path = str(item.get("source_path", ""))
        line = int(item.get("lineno", 1))
        marker = str(item.get("marker", ""))
        excerpt = str(item.get("text", ""))
        haystack = f"{path} {marker} {excerpt}".casefold()
        rows.append(
            "<tr data-todo-row "
            f'data-index="{index}" '
            f'data-marker="{_escape(marker)}" '
            f'data-file="{_escape(path)}" '
            f'data-search="{_escape(haystack)}">'
            f'<td><span class="badge">{_escape(marker)}</span></td>'
            f"<td>{_source_link(path, line)}</td>"
            f"<td><code>{_escape(excerpt)}</code></td></tr>"
        )
    table_rows = "\n".join(rows) or ('<tr><td colspan="3">没有发现待办标记。</td></tr>')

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
        file_id = f"file-{_source_id(path, 1)}"
        rendered_sources.append(
            f'<details class="source-file" id="{file_id}">'
            f"<summary>{_escape(path)}</summary><pre><code>"
            + "\n".join(rendered_lines)
            + "</code></pre></details>"
        )

    title = f"待办标记：{report.get('project', '项目')}"
    export_items = []
    for item in items:
        context_start, context_lines = _item_context(report, item)
        export_items.append(
            {
                "source_path": item["source_path"],
                "lineno": item["lineno"],
                "marker": item["marker"],
                "text": item["text"],
                "context_start": context_start,
                "context_lines": context_lines,
            }
        )
    export_data = json.dumps(
        {"project": report.get("project", "项目"), "items": export_items},
        ensure_ascii=False,
    ).replace("<", "\\u003c")
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_escape(title)}</title>
<style>
:root {{ color-scheme: light; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; color: #202b3c; background: #f4f6fa; }}
* {{ box-sizing: border-box; }} body {{ margin: 0; }}
main {{ max-width: 1180px; margin: 0 auto; padding: 28px 22px 56px; }}
h1, h2 {{ margin: 0 0 12px; }} .intro {{ color: #56647a; margin: 0 0 22px; }}
.panel {{ background: white; border: 1px solid #dce2ec; border-radius: 10px; padding: 18px; margin: 16px 0; box-shadow: 0 2px 8px #26364b0b; }}
.filters {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin: 14px 0; }}
label {{ display: grid; gap: 5px; color: #56647a; font-size: 13px; }} input, select {{ width: 100%; padding: 9px 10px; border: 1px solid #cbd4e1; border-radius: 6px; background: white; color: inherit; font: inherit; }}
.toolbar {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; }} button {{ border: 1px solid #145b9c; border-radius: 6px; padding: 8px 12px; background: #145b9c; color: white; cursor: pointer; font: inherit; }} button:hover {{ background: #104b81; }}
table {{ width: 100%; border-collapse: collapse; }} th, td {{ text-align: left; vertical-align: top; border-bottom: 1px solid #e8ecf2; padding: 10px 8px; }} th {{ color: #56647a; font-size: 13px; }} code {{ white-space: pre-wrap; overflow-wrap: anywhere; }}
.badge {{ display: inline-block; border-radius: 999px; padding: 2px 8px; background: #fff1d8; color: #815307; font-size: 12px; font-weight: 700; }}
a {{ color: #145b9c; }} .muted {{ color: #647187; }} .source-file summary {{ cursor: pointer; font-weight: 600; padding: 8px 0; }}
pre {{ overflow: auto; background: #111a29; color: #e3eaf4; border-radius: 7px; padding: 12px 0; font: 13px/1.65 ui-monospace, SFMono-Regular, Consolas, monospace; }}
.code-line {{ display: block; min-width: max-content; padding: 0 14px; scroll-margin-top: 14px; }} .line-number {{ color: #7d8da5; user-select: none; }} .line-text {{ white-space: pre; }}
.source-target {{ background: #344a35; }} .source-target:target {{ background: #466a37; box-shadow: inset 3px 0 #a8db73; }}
@media (max-width: 680px) {{ main {{ padding: 18px 12px 38px; }} .filters {{ grid-template-columns: 1fr; }} table {{ font-size: 14px; }} }}
</style>
</head>
<body><main>
<h1>{_escape(title)}</h1>
<p class="intro">共发现 {len(items)} 项，可按目录、文件、标记和关键词筛选；点击位置即可查看源码，筛选结果可导出 Markdown 待办清单。</p>
<section class="panel" aria-labelledby="list-title"><h2 id="list-title">待办清单</h2>
<div class="filters">
<label>搜索<input id="todo-search" type="search" placeholder="搜索文件、类别或附近文本"></label>
<label>标记类别<select id="marker-filter"><option value="">全部类别</option>{options(markers)}</select></label>
<label>目录<select id="directory-filter"><option value="">全部目录</option>{options(directories)}</select></label>
<label>文件<select id="file-filter"><option value="">全部文件</option>{options(paths)}</select></label>
<label>路径包含<input id="path-filter" type="search" placeholder="例如 src/services"></label>
</div>
<div class="toolbar"><p id="todo-count" class="muted" role="status">显示 {len(items)} / {len(items)} 项</p><button id="export-markdown" type="button">导出当前结果为 Markdown</button></div>
<table><thead><tr><th>类别</th><th>源码位置</th><th>附近文本</th></tr></thead><tbody>{table_rows}</tbody></table>
</section>
<section class="panel" aria-labelledby="source-title"><h2 id="source-title">源码</h2>
<p class="muted">源码直接保存在此 HTML 中，无需启动服务或联网。</p>
{"".join(rendered_sources) or "<p>没有可展示的源码。</p>"}
</section>
</main><script>
(() => {{
  const report = {export_data};
  const rows = [...document.querySelectorAll('[data-todo-row]')];
  const search = document.getElementById('todo-search');
  const marker = document.getElementById('marker-filter');
  const file = document.getElementById('file-filter');
  const directory = document.getElementById('directory-filter');
  const path = document.getElementById('path-filter');
  const count = document.getElementById('todo-count');
  function update() {{
    const query = search.value.trim().toLocaleLowerCase();
    const pathQuery = path.value.trim().toLocaleLowerCase();
    let visible = 0;
    for (const row of rows) {{
      const show = (!query || row.dataset.search.includes(query))
        && (!marker.value || row.dataset.marker === marker.value)
        && (!directory.value || row.dataset.file.startsWith(directory.value + '/'))
        && (!pathQuery || row.dataset.file.toLocaleLowerCase().includes(pathQuery))
        && (!file.value || row.dataset.file === file.value);
      row.hidden = !show;
      if (show) visible += 1;
    }}
    count.textContent = `显示 ${{visible}} / ${{rows.length}} 项`;
  }}
  [search, marker, directory, file, path].forEach(control => control.addEventListener('input', update));
  [marker, directory, file].forEach(control => control.addEventListener('change', update));
  document.getElementById('export-markdown').addEventListener('click', () => {{
    const items = rows.filter(row => !row.hidden).map(row => report.items[Number(row.dataset.index)]);
    const inlineCode = value => {{
      const text = String(value).split('\\n').join(' ').split('\\r').join(' ');
      const runs = text.match(/`+/g) || [];
      const fence = '`'.repeat(Math.max(0, ...runs.map(run => run.length)) + 1);
      return fence + ' ' + text + ' ' + fence;
    }};
    const lines = ['# 待办清单：' + report.project, '', `共 **${{items.length}}** 项。源码位置使用项目相对路径，行号从 1 开始。`, ''];
    if (!items.length) lines.push('没有发现待办标记。');
    for (const item of items) {{
      const location = item.source_path + ':' + item.lineno;
      const href = item.source_path.split('/').map(encodeURIComponent).join('/') + '#L' + item.lineno;
      lines.push('- [ ] ' + inlineCode(item.marker) + ' [' + location.replaceAll('[', '\\\\[').replaceAll(']', '\\\\]') + '](' + href + ') — ' + inlineCode(item.text), '');
      if (item.context_lines.length) {{
        const snippet = item.context_lines.map((code, index) => {{
          const number = item.context_start + index;
          return String(number).padStart(4, ' ') + (number === item.lineno ? ' → ' : '   ') + code;
        }});
        const runs = snippet.join('\\n').match(/`+/g) || [];
        const fence = '`'.repeat(Math.max(2, ...runs.map(run => run.length)) + 1);
        lines.push('  ' + fence + 'text', ...snippet.map(code => '  ' + code), '  ' + fence, '');
      }}
    }}
    const blob = new Blob([lines.join('\\n').trimEnd() + '\\n'], {{ type: 'text/markdown;charset=utf-8' }});
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'todo-list.md';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }});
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
</script></body></html>
"""
