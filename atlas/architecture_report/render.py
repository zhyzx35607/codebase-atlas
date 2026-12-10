"""Self-contained HTML rendering for architecture overviews."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any


def _source_link(uri: str, label: str, css_class: str = "") -> str:
    class_attribute = f' class="{css_class}"' if css_class else ""
    return (
        f'<a{class_attribute} href="{html.escape(uri, quote=True)}">'
        f"{html.escape(label)}</a>"
    )


def render_html(report: dict[str, Any]) -> str:
    """Render an offline HTML page with links to exact source lines."""
    languages = report["languages"]
    frameworks = report["frameworks"]
    dependencies = report["dependencies"]
    entry_files = report["entry_files"]
    key_files = report["key_files"]

    language_items = (
        "".join(
            f"<li><strong>{html.escape(language['name'])}</strong>"
            f"<span>{language['files']} 个文件</span></li>"
            for language in languages
        )
        or '<li class="empty">没有识别到常见源码语言。</li>'
    )

    framework_items = []
    for framework in frameworks:
        dependency = report["framework_sources"][framework]
        framework_items.append(
            "<li>"
            + _source_link(
                dependency["source_uri"],
                framework,
                "framework-link",
            )
            + f"<span>{html.escape(dependency['name'])}</span></li>"
        )
    framework_body = (
        "".join(framework_items)
        or '<li class="empty">未从项目清单或导入语句中识别到常见框架。</li>'
    )

    entry_items = (
        "".join(
            "<li>"
            + _source_link(
                entry["source_uri"], f"{entry['path']}:{entry['line']}", "file-link"
            )
            + f"<span>{html.escape(entry['reason'])}</span></li>"
            for entry in entry_files
        )
        or '<li class="empty">未识别到常见入口文件。</li>'
    )

    key_items = (
        "".join(
            "<li>"
            + _source_link(
                item["source_uri"], f"{item['path']}:{item['line']}", "file-link"
            )
            + f"<span>{html.escape(item['reason'])}</span></li>"
            for item in key_files
        )
        or '<li class="empty">当前索引未发现明显的模块依赖中心。</li>'
    )

    dependency_items = []
    for dependency in dependencies:
        usage = dependency.get("used_at")
        usage_link = ""
        if usage:
            usage_uri = (
                Path(report["root"]) / usage["source_path"]
            ).resolve().as_uri() + f"#L{usage['source_line']}"
            usage_label = f"导入位置 {usage['source_path']}:{usage['source_line']}"
            usage_link = _source_link(
                usage_uri,
                usage_label,
                "usage-link",
            )
        source_label = f"{dependency['source_path']}:{dependency['source_line']}"
        source_link = _source_link(dependency["source_uri"], source_label, "file-link")
        dependency_items.append(
            "<tr>"
            f"<td><strong>{html.escape(dependency['name'])}</strong></td>"
            f"<td>{html.escape(dependency['version'])}</td>"
            f"<td>{source_link}"
            f"{usage_link}</td>"
            "</tr>"
        )
    dependency_body = (
        "".join(dependency_items)
        or '<tr><td colspan="3" class="empty">没有从清单或导入语句中发现关键依赖。</td></tr>'
    )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>项目技术栈与关键依赖概览 — {html.escape(report["project"])}</title>
<style>
:root {{ color-scheme: light; --ink: #18233a; --muted: #62708a; --line: #dce3ee; --blue: #2459a6; --paper: #f4f7fb; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--paper); color: var(--ink); font: 15px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }}
main {{ max-width: 1100px; margin: 0 auto; padding: 40px 24px 64px; }}
header {{ margin-bottom: 28px; }}
h1 {{ margin: 0 0 8px; font-size: clamp(25px, 4vw, 36px); letter-spacing: -.035em; }}
header p {{ margin: 0; color: var(--muted); overflow-wrap: anywhere; }}
.grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; align-items: start; }}
section {{ min-width: 0; padding: 20px; border: 1px solid var(--line); border-radius: 12px; background: #fff; box-shadow: 0 5px 18px #18233a0a; }}
section.wide {{ grid-column: 1 / -1; }}
h2 {{ margin: 0 0 14px; font-size: 18px; }}
ul {{ margin: 0; padding: 0; list-style: none; }}
li {{ display: flex; justify-content: space-between; align-items: baseline; gap: 16px; padding: 9px 0; border-top: 1px solid #edf0f5; }}
li:first-child {{ border-top: 0; }}
li span, .empty {{ color: var(--muted); }}
a {{ color: var(--blue); text-decoration-thickness: 1px; text-underline-offset: 3px; }}
a:hover {{ color: #123a78; }}
.file-link, .framework-link {{ font-weight: 600; overflow-wrap: anywhere; }}
.usage-link {{ display: inline-block; margin: 4px 10px 0 0; font-size: 12px; }}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ padding: 10px 8px; border-top: 1px solid #edf0f5; text-align: left; vertical-align: top; }}
th {{ border-top: 0; color: var(--muted); font-size: 12px; font-weight: 600; }}
td:first-child {{ width: 25%; }}
.empty {{ padding: 12px 0; }}
@media (max-width: 680px) {{ main {{ padding: 24px 14px 40px; }} .grid {{ grid-template-columns: 1fr; }} section.wide {{ grid-column: auto; }} table {{ font-size: 13px; }} }}
</style>
</head>
<body>
<main>
<header><h1>项目技术栈与关键依赖概览</h1><p>{html.escape(report["project"])}</p></header>
<div class="grid">
<section><h2>主要语言</h2><ul>{language_items}</ul></section>
<section><h2>框架</h2><ul>{framework_body}</ul></section>
<section><h2>入口文件</h2><ul>{entry_items}</ul></section>
<section><h2>关键文件</h2><ul>{key_items}</ul></section>
<section class="wide"><h2>依赖清单</h2><table><thead><tr><th>依赖</th><th>版本</th><th>来源位置</th></tr></thead><tbody>{dependency_body}</tbody></table></section>
</div>
</main>
</body>
</html>
"""


__all__ = ["render_html"]
