"""Render a self-contained, filterable HTML source-file report."""

from __future__ import annotations

import html
from typing import Any
from urllib.parse import quote


def _source_href(path: str, source_root: str) -> str:
    prefix = quote(source_root, safe="/.:~-")
    if prefix and not prefix.endswith("/"):
        prefix += "/"
    return f"{prefix}{quote(path, safe='/~.-')}#L1"


def render_html(report: dict[str, Any], *, source_root: str = ".") -> str:
    """Render an offline report with relative links back to source files."""
    sort_by = report["sort_by"]
    sort_labels = {"size": "文件大小", "lines": "源码行数"}
    sort_key = "size_bytes" if sort_by == "size" else "lines"
    table_rows = []
    for item in report["files"]:
        path = str(item["path"])
        href = html.escape(_source_href(path, source_root), quote=True)
        safe_path = html.escape(path)
        size_bytes = int(item["size_bytes"])
        lines = int(item["lines"])
        table_rows.append(
            f'<tr data-path="{html.escape(path, quote=True)}" '
            f'data-size="{size_bytes}" data-lines="{lines}">'
            f'<td><a href="{href}">{safe_path}</a></td>'
            f'<td class="number">{size_bytes:,} B</td>'
            f'<td class="number">{lines:,}</td>'
            "</tr>"
        )
    if not table_rows:
        table_rows.append(
            '<tr><td colspan="3" class="empty">没有发现可报告的 Python 或 Rust 源文件。</td></tr>'
        )

    project = html.escape(str(report["project"]))
    sort_label = sort_labels[sort_by]
    shown_count = len(report["files"])
    total_count = int(report["total_files"])
    limit = int(report["limit"])
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>大文件与代码行数报告 — {project}</title>
<style>
:root {{ color-scheme: light; --ink: #18233a; --muted: #62708a; --line: #dce3ee; --blue: #2459a6; --paper: #f4f7fb; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--paper); color: var(--ink); font: 15px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }}
main {{ max-width: 1120px; margin: 0 auto; padding: 38px 22px 64px; }}
header {{ margin-bottom: 22px; }}
h1 {{ margin: 0 0 8px; font-size: clamp(25px, 4vw, 36px); letter-spacing: -.035em; }}
header p {{ margin: 0; color: var(--muted); overflow-wrap: anywhere; }}
section {{ padding: 20px; border: 1px solid var(--line); border-radius: 12px; background: #fff; box-shadow: 0 5px 18px #18233a0a; }}
.controls {{ display: flex; justify-content: space-between; align-items: center; gap: 16px; margin-bottom: 14px; }}
.controls label {{ color: var(--muted); }}
input {{ width: min(100%, 360px); padding: 9px 11px; border: 1px solid var(--line); border-radius: 7px; font: inherit; }}
.summary {{ color: var(--muted); }}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ padding: 10px 8px; border-top: 1px solid #edf0f5; text-align: left; vertical-align: top; }}
th {{ border-top: 0; color: var(--muted); font-size: 12px; font-weight: 600; }}
th button {{ padding: 0; border: 0; background: none; color: inherit; font: inherit; cursor: pointer; }}
td:first-child {{ overflow-wrap: anywhere; }}
.number {{ width: 150px; text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
a {{ color: var(--blue); text-decoration-thickness: 1px; text-underline-offset: 3px; }}
a:hover {{ color: #123a78; }}
.empty {{ padding: 18px 8px; color: var(--muted); text-align: center; }}
@media (max-width: 680px) {{ main {{ padding: 24px 14px 40px; }} .controls {{ align-items: stretch; flex-direction: column; }} .number {{ width: auto; }} table {{ font-size: 13px; }} }}
</style>
</head>
<body>
<main>
<header><h1>大文件与代码行数报告</h1><p>{project}</p></header>
<section>
<div class="controls"><label for="filter">筛选路径或指标：<input id="filter" type="search" placeholder="输入文件路径、大小或行数"></label>
<span class="summary">当前按{sort_label}降序排列，显示 {shown_count} / {total_count} 个源文件（上限 {limit}）。源码行数按物理行统计，包含空行与注释。</span></div>
<table><thead><tr>
<th><button type="button" data-key="path" data-type="text" data-direction="">文件路径 <span aria-hidden="true">↕</span></button></th>
<th class="number"><button type="button" data-key="size" data-type="number" data-direction="{"desc" if sort_key == "size_bytes" else ""}">文件大小（字节） <span aria-hidden="true">{"↓" if sort_key == "size_bytes" else "↕"}</span></button></th>
<th class="number"><button type="button" data-key="lines" data-type="number" data-direction="{"desc" if sort_key == "lines" else ""}">源码行数 <span aria-hidden="true">{"↓" if sort_key == "lines" else "↕"}</span></button></th>
</tr></thead><tbody>{"".join(table_rows)}</tbody></table>
</section>
</main>
<script>
const body = document.querySelector('tbody');
const filter = document.querySelector('#filter');
const rows = Array.from(body.querySelectorAll('tr[data-path]'));
filter.addEventListener('input', () => {{
  const query = filter.value.trim().toLocaleLowerCase();
  for (const row of rows) row.hidden = !row.textContent.toLocaleLowerCase().includes(query);
}});
for (const button of document.querySelectorAll('th button')) {{
  button.addEventListener('click', () => {{
    const direction = button.dataset.direction === 'desc' ? 'asc' : 'desc';
    button.dataset.direction = direction;
    for (const other of document.querySelectorAll('th button span')) other.textContent = '↕';
    button.querySelector('span').textContent = direction === 'desc' ? '↓' : '↑';
    rows.sort((left, right) => {{
      const first = left.dataset[button.dataset.key];
      const second = right.dataset[button.dataset.key];
      const result = button.dataset.type === 'number'
        ? Number(first) - Number(second)
        : first.localeCompare(second, 'zh-CN');
      return direction === 'desc' ? -result : result;
    }});
    for (const row of rows) body.append(row);
  }});
}}
</script>
</body>
</html>
"""


__all__ = ["render_html"]
