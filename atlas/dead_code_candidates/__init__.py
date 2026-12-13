"""Find Python functions with no resolved project call sites."""

from __future__ import annotations

import csv
import html
import io
import tokenize
from pathlib import Path
from typing import Any
from urllib.parse import quote

from codebase_atlas.indexer import index_project


def analyze(project: str | Path) -> dict[str, Any]:
    """List Python functions without a resolved incoming call edge."""
    root = Path(project).expanduser().resolve()
    data = index_project(root)
    symbols = {
        symbol["id"]: symbol
        for symbol in data["symbols"]
        if symbol.get("kind") == "function" and symbol.get("path", "").endswith(".py")
    }
    all_symbols = {symbol["id"]: symbol for symbol in data["symbols"]}
    class_scopes = {
        (symbol.get("module"), symbol.get("qualname"))
        for symbol in all_symbols.values()
        if symbol.get("kind") == "class"
    }
    called = {
        reference["to"]
        for reference in data["references"]
        if reference.get("kind") == "call"
        and reference.get("resolved")
        and reference.get("to")
    }
    called_class_scopes = {
        (all_symbols[symbol_id]["module"], all_symbols[symbol_id]["qualname"])
        for symbol_id in called
        if symbol_id in all_symbols and all_symbols[symbol_id].get("kind") == "class"
    }
    called.update(
        symbol_id
        for symbol_id, symbol in symbols.items()
        if symbol["name"] in {"__init__", "__new__"}
        and (symbol["module"], symbol["qualname"].rpartition(".")[0])
        in called_class_scopes
    )

    exported: set[str] = set()
    exported_classes: set[tuple[str, str]] = set()
    for module in data["modules"]:
        exports = module.get("exports")
        if not exports:
            continue
        module_symbols = [
            symbol
            for symbol in all_symbols.values()
            if symbol.get("module") == module["id"]
        ]
        for name in exports:
            exported_classes.update(
                (symbol["module"], symbol["qualname"])
                for symbol in module_symbols
                if symbol.get("kind") == "class" and symbol.get("qualname") == name
            )
            for symbol in module_symbols:
                if symbol.get("kind") == "function" and symbol.get("qualname") == name:
                    exported.add(symbol["id"])
            for imported in module.get("imports", []):
                if imported.get("scope") is not None:
                    continue
                local_name = imported.get("alias") or imported.get("name")
                imported_symbol = all_symbols.get(imported.get("symbol"))
                if local_name == name and imported_symbol:
                    if imported_symbol.get("kind") == "function":
                        exported.add(imported_symbol["id"])
                    elif imported_symbol.get("kind") == "class":
                        exported_classes.add(
                            (imported_symbol["module"], imported_symbol["qualname"])
                        )

    for symbol in symbols.values():
        parent_qualname = symbol["qualname"].rpartition(".")[0]
        parent_class = (symbol["module"], parent_qualname)
        if parent_class in exported_classes:
            exported.add(symbol["id"])

    routed: dict[str, list[dict[str, Any]]] = {}
    for route in data["routes"]:
        handler = route.get("handler")
        if handler in symbols:
            routed.setdefault(handler, []).append(route)

    candidates = []
    for symbol in symbols.values():
        if symbol["id"] in called:
            continue
        flags = []
        if symbol["id"] in exported:
            flags.append("__all__ 公开导出")
        route_entries = routed.get(symbol["id"], [])
        if route_entries:
            flags.append("路由处理函数")
        source_path = (root / symbol["path"]).resolve()
        with tokenize.open(source_path) as source_file:
            source_lines = source_file.read().splitlines()
        line_number = symbol["lineno"]
        routes = [
            {
                "methods": route.get("methods", []),
                "path": route.get("path") or route.get("path_expression") or "动态路径",
            }
            for route in route_entries
        ]
        candidates.append(
            {
                "id": symbol["id"],
                "symbol": symbol["name"],
                "qualname": symbol["qualname"],
                "path": symbol["path"],
                "line": symbol["lineno"],
                "status": "未发现调用者",
                "review_flags": flags,
                "routes": routes,
                "source_uri": f"{source_path.as_uri()}#L{symbol['lineno']}",
                "source_preview": [
                    {"number": number, "text": source_lines[number - 1]}
                    for number in range(
                        max(1, line_number - 2),
                        min(len(source_lines), line_number + 2) + 1,
                    )
                ],
            }
        )

    candidates.sort(
        key=lambda item: (item["path"].casefold(), item["line"], item["qualname"])
    )
    return {
        "project": str(root),
        "functions_scanned": len(symbols),
        "candidate_count": len(candidates),
        "candidates": candidates,
        "note": "未发现可解析的项目内直接调用者不代表函数可以删除；请检查动态调用、外部消费者和框架入口。",
    }


def render_csv(report: dict[str, Any]) -> str:
    """Render a spreadsheet-friendly candidate list."""
    output = io.StringIO(newline="")
    fields = ["symbol", "path", "line", "status", "review_flags", "qualname"]
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for candidate in report["candidates"]:
        writer.writerow(
            {
                "symbol": candidate["symbol"],
                "path": candidate["path"],
                "line": candidate["line"],
                "status": candidate["status"],
                "review_flags": "；".join(candidate["review_flags"]),
                "qualname": candidate["qualname"],
            }
        )
    return "\ufeff" + output.getvalue()


def render_html(report: dict[str, Any], csv_path: Path | None = None) -> str:
    """Render an offline, searchable HTML review list."""
    project = html.escape(report["project"])
    csv_link = ""
    if csv_path is not None:
        csv_name = quote(csv_path.as_posix(), safe="/..")
        if csv_name.startswith("//"):
            csv_name = f"%2F{csv_name[1:]}"
        csv_link = (
            f'<a class="export" href="{html.escape(csv_name, quote=True)}">下载 CSV</a>'
        )

    rows = []
    previews = []
    for index, candidate in enumerate(report["candidates"]):
        flags = candidate["review_flags"] or ["未识别到公开入口标记"]
        route_text = "；".join(
            f"{', '.join(route['methods'])} {route['path']}"
            for route in candidate["routes"]
        )
        source_anchor = f"source-{index}"
        rows.append(
            "<tr>"
            f"<td><code>{html.escape(candidate['symbol'])}</code>"
            f"<small>{html.escape(candidate['qualname'])}</small></td>"
            f'<td><a href="#{source_anchor}">'
            f"{html.escape(candidate['path'])}:{candidate['line']}</a></td>"
            f'<td><span class="status">{html.escape(candidate["status"])}</span></td>'
            f"<td>{'；'.join(html.escape(flag) for flag in flags)}"
            f"{f'<small>{html.escape(route_text)}</small>' if route_text else ''}</td>"
            "</tr>"
        )
        source_lines = []
        for line in candidate["source_preview"]:
            highlighted = line["number"] == candidate["line"]
            line_class = (
                ' class="source-line definition"'
                if highlighted
                else ' class="source-line"'
            )
            line_id = f' id="{source_anchor}"' if highlighted else ""
            source_lines.append(
                f'<span{line_class}{line_id}><span class="line-number">'
                f"{line['number']:>5}</span> {html.escape(line['text'])}</span>"
            )
        previews.append(
            '<article class="source-card">'
            f"<h3>{html.escape(candidate['path'])}:{candidate['line']} — "
            f"{html.escape(candidate['qualname'])}</h3>"
            f'<a class="raw-source" href="{html.escape(candidate["source_uri"], quote=True)}">'
            "打开原始文件</a>"
            f"<pre><code>{''.join(source_lines)}</code></pre></article>"
        )
    body = "\n".join(rows) or '<tr><td colspan="4">没有发现候选函数。</td></tr>'
    source_body = "\n".join(previews) or "<p>没有可展示的源码。</p>"
    return f"""<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>无调用者函数候选清单</title>
<style>
:root{{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;color:#1d2939;background:#f4f6fa}}
body{{margin:0}}main{{max-width:1180px;margin:0 auto;padding:36px 22px}}header,.panel{{background:#fff;border:1px solid #dce3ec;border-radius:12px;padding:24px}}
h1{{margin:5px 0 8px;font-size:28px}}p{{line-height:1.65;color:#59677a}}.count{{font-size:14px;color:#405570}}.toolbar{{display:flex;gap:12px;align-items:center;margin:20px 0}}
input{{flex:1;min-width:180px;padding:10px 12px;border:1px solid #cbd5e1;border-radius:7px;font:inherit}}.export{{padding:10px 14px;background:#174ea6;color:white;border-radius:7px;text-decoration:none}}
.table-wrap{{overflow:auto}}table{{width:100%;border-collapse:collapse;text-align:left}}th,td{{padding:13px 12px;border-bottom:1px solid #e7ebf1;vertical-align:top}}th{{font-size:12px;color:#5d6c80;background:#f8fafc}}
td{{font-size:14px}}td a{{color:#1756a3}}small{{display:block;color:#748195;margin-top:5px;overflow-wrap:anywhere}}code{{font-size:13px}}.status{{color:#8a4b08;background:#fff5e5;border-radius:5px;padding:4px 7px;white-space:nowrap}}
.source-list{{margin-top:20px}}.source-card{{margin-top:14px;padding:18px;border:1px solid #dce3ec;border-radius:10px;background:#fff}}.source-card h3{{margin:0 0 8px;font-size:16px;overflow-wrap:anywhere}}.raw-source{{font-size:13px;color:#1756a3}}pre{{overflow:auto;padding:12px;background:#f8fafc;border-radius:7px;line-height:1.55}}pre code{{white-space:pre}}.source-line{{display:block}}.line-number{{display:inline-block;width:4em;color:#8793a3;text-align:right;user-select:none}}.definition{{background:#fff0bc;scroll-margin-top:16px}}
.note{{font-size:13px;background:#fff9eb;border-left:3px solid #e5a323;padding:10px 14px;margin-top:18px}}@media(max-width:650px){{main{{padding:16px 10px}}header,.panel{{padding:16px}}h1{{font-size:23px}}.toolbar{{align-items:stretch;flex-direction:column}}}}
</style>
<main>
<header><p>CODEBASE ATLAS · 静态审阅报告</p><h1>无调用者函数候选清单</h1>
<p>项目：<code>{project}</code></p><p class="count">扫描 {report["functions_scanned"]} 个 Python 函数，发现 {report["candidate_count"]} 个候选</p>
<p class="note">{html.escape(report["note"])}</p></header>
<section class="panel"><div class="toolbar"><input id="filter" type="search" placeholder="按符号、路径或入口标记筛选" aria-label="筛选候选函数">{csv_link}</div>
<div class="table-wrap"><table><thead><tr><th>符号</th><th>源码位置</th><th>扫描结果</th><th>入口标记与审阅提示</th></tr></thead>
<tbody id="candidates">{body}</tbody></table></div></section>
<section class="source-list"><h2>源码上下文</h2>{source_body}</section></main>
<script>const filter=document.querySelector('#filter');filter.addEventListener('input',()=>{{const query=filter.value.toLocaleLowerCase();document.querySelectorAll('#candidates tr').forEach(row=>{{row.hidden=!row.textContent.toLocaleLowerCase().includes(query)}})}});</script>
</html>
"""


__all__ = ["analyze", "render_csv", "render_html"]
