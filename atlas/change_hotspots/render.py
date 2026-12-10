"""生成可离线浏览的 Git 变更热点 HTML 报告。"""

from __future__ import annotations

import html
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote


def _source_href(
    report: dict[str, Any], path: str, source_root: str | Path | None
) -> str:
    if source_root is None:
        return (
            Path(report["git_root"]) / Path(*PurePosixPath(path).parts)
        ).resolve().as_uri() + "#L1"

    prefix = str(source_root)
    if Path(prefix).is_absolute():
        return (
            Path(prefix) / Path(*PurePosixPath(path).parts)
        ).resolve().as_uri() + "#L1"
    encoded_prefix = quote(prefix, safe="/.:~-")
    encoded_path = quote(path, safe="/~.-")
    if encoded_prefix and not encoded_prefix.endswith("/"):
        encoded_prefix += "/"
    return f"{encoded_prefix}{encoded_path}#L1"


def _sort_button(column: int, label: str, data_type: str = "text") -> str:
    return (
        f'<button class="sort-button" type="button" data-column="{column}" '
        f'data-type="{data_type}" data-direction="desc">'
        f'{html.escape(label)} <span aria-hidden="true">↕</span></button>'
    )


def render_html(
    report: dict[str, Any], *, source_root: str | Path | None = None
) -> str:
    """渲染热点报告。`source_root` 是从 HTML 目录到 Git 根目录的 URL 前缀。"""
    files = report.get("files", [])
    modules = report.get("modules", [])
    file_rows = []
    for item in files:
        path = str(item["path"])
        safe_path = html.escape(path, quote=True)
        if item.get("exists"):
            href = html.escape(_source_href(report, path, source_root), quote=True)
            path_cell = (
                f'<a class="source-link" href="{href}" data-repo-path="{safe_path}">'
                f"{html.escape(path)}</a>"
            )
        else:
            path_cell = (
                f'<span class="deleted-path" data-repo-path="{safe_path}">'
                f"{html.escape(path)}（源码已删除）</span>"
            )
        file_rows.append(
            f'<tr data-change-count="{int(item["changes"])}">'
            f"<td>{path_cell}</td>"
            f"<td>{html.escape(str(item['module']))}</td>"
            f'<td class="number" data-value="{int(item["changes"])}">{int(item["changes"])}</td>'
            f'<td class="number" data-value="{int(item.get("commit_count", item["changes"]))}">'
            f"{int(item.get('commit_count', item['changes']))}</td>"
            f"</tr>"
        )
    if not file_rows:
        file_rows.append(
            '<tr><td colspan="4" class="empty">该提交范围内没有文件变更。</td></tr>'
        )

    module_rows = []
    for item in modules:
        module_rows.append(
            f'<tr data-change-count="{int(item["changes"])}">'
            f"<td>{html.escape(str(item['name']))}</td>"
            f'<td class="number" data-value="{int(item["file_count"])}">{int(item["file_count"])}</td>'
            f'<td class="number" data-value="{int(item["changes"])}">{int(item["changes"])}</td>'
            f'<td class="number" data-value="{int(item.get("commit_count", item["changes"]))}">'
            f"{int(item.get('commit_count', item['changes']))}</td>"
            f"</tr>"
        )
    if not module_rows:
        module_rows.append('<tr><td colspan="4" class="empty">暂无模块热点。</td></tr>')

    revision_range = html.escape(str(report.get("revision_range", "")))
    project = html.escape(str(report.get("git_root", report.get("project", ""))))
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>代码变更热点 — {project}</title>
<style>
:root {{ color-scheme: light; --ink: #18233a; --muted: #62708a; --line: #dce3ee; --blue: #2459a6; --paper: #f4f7fb; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--paper); color: var(--ink); font: 15px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }}
main {{ max-width: 1120px; margin: 0 auto; padding: 38px 22px 64px; }}
header {{ margin-bottom: 24px; }}
h1 {{ margin: 0 0 8px; font-size: clamp(25px, 4vw, 36px); letter-spacing: -.035em; }}
header p {{ margin: 0; color: var(--muted); overflow-wrap: anywhere; }}
.stats {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin: 22px 0; }}
.stat, section {{ border: 1px solid var(--line); border-radius: 12px; background: #fff; box-shadow: 0 5px 18px #18233a0a; }}
.stat {{ padding: 14px 17px; }}
.stat strong {{ display: block; font-size: 23px; }}
.stat span {{ color: var(--muted); font-size: 13px; }}
section {{ margin-top: 18px; padding: 19px; }}
h2 {{ margin: 0 0 12px; font-size: 18px; }}
.table-wrap {{ overflow-x: auto; }}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ padding: 10px 9px; border-top: 1px solid #edf0f5; text-align: left; vertical-align: top; }}
th {{ color: var(--muted); font-size: 12px; font-weight: 600; white-space: nowrap; }}
th.number, td.number {{ text-align: right; font-variant-numeric: tabular-nums; }}
.sort-button {{ border: 0; padding: 0; background: transparent; color: inherit; font: inherit; cursor: pointer; }}
.sort-button:hover {{ color: var(--blue); }}
a {{ color: var(--blue); text-decoration-thickness: 1px; text-underline-offset: 3px; overflow-wrap: anywhere; }}
a:hover {{ color: #123a78; }}
.deleted-path, .empty, footer {{ color: var(--muted); }}
footer {{ margin-top: 17px; font-size: 12px; }}
@media (max-width: 660px) {{ main {{ padding: 24px 13px 40px; }} .stats {{ grid-template-columns: 1fr; }} section {{ padding: 14px 10px; }} table {{ font-size: 13px; }} th, td {{ padding: 8px 6px; }} }}
</style>
</head>
<body>
<main>
<header><h1>代码变更热点</h1><p>{project}　·　Git 范围：{revision_range}</p></header>
<div class="stats">
<div class="stat"><strong>{int(report.get("commit_count", 0))}</strong><span>提交</span></div>
<div class="stat"><strong>{int(report.get("total_changes", 0))}</strong><span>文件变更次数</span></div>
<div class="stat"><strong>{len(modules)}</strong><span>活跃目录模块</span></div>
</div>
<section>
<h2>模块热点</h2>
<div class="table-wrap"><table id="hotspots-modules" data-sortable="true"><thead><tr>
<th>{_sort_button(0, "模块")}</th><th class="number">{_sort_button(1, "文件数", "number")}</th>
<th class="number">{_sort_button(2, "变更次数", "number")}</th><th class="number">{_sort_button(3, "涉及提交", "number")}</th>
</tr></thead><tbody>{"".join(module_rows)}</tbody></table></div>
</section>
<section>
<h2>文件热点</h2>
<div class="table-wrap"><table id="hotspots-files" data-sortable="true"><thead><tr>
<th>{_sort_button(0, "仓库相对路径")}</th><th>{_sort_button(1, "模块")}</th>
<th class="number">{_sort_button(2, "变更次数", "number")}</th><th class="number">{_sort_button(3, "涉及提交", "number")}</th>
</tr></thead><tbody>{"".join(file_rows)}</tbody></table></div>
</section>
<footer>文件和模块默认按变更次数从高到低排列。点击表头可以更改排序；文件路径以仓库相对路径显示。</footer>
</main>
<script>
document.querySelectorAll('table[data-sortable="true"] .sort-button').forEach(button => {{
  button.addEventListener('click', () => {{
    const table = button.closest('table');
    const tbody = table.tBodies[0];
    const column = Number(button.dataset.column);
    const ascending = button.dataset.direction === 'desc';
    button.dataset.direction = ascending ? 'asc' : 'desc';
    const rows = Array.from(tbody.rows).filter(row => row.cells.length > column);
    rows.sort((left, right) => {{
      const a = left.cells[column].dataset.value ?? left.cells[column].textContent.trim();
      const b = right.cells[column].dataset.value ?? right.cells[column].textContent.trim();
      const comparison = button.dataset.type === 'number'
        ? Number(a) - Number(b)
        : a.localeCompare(b, 'zh-CN', {{ numeric: true, sensitivity: 'base' }});
      return ascending ? comparison : -comparison;
    }});
    rows.forEach(row => tbody.appendChild(row));
  }});
}});
</script>
</body>
</html>
"""


__all__ = ["render_html"]
