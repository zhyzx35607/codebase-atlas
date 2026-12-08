from __future__ import annotations

import re
from html import escape
from pathlib import Path
from typing import Any


def _symbol_name(symbol: dict[str, Any]) -> str:
    return symbol["name"] if symbol["kind"] == "module" else symbol["qualname"]


def _caller_name(caller: dict[str, Any]) -> str:
    if caller["qualname"] == "<module>":
        return f"{caller['module']} (module code)"
    return f"{caller['module']}.{caller['qualname']}"


def _public_names(risk: dict[str, Any]) -> list[str]:
    entries = risk["entry_points"]
    if entries:
        return entries
    symbol = risk["symbol"]
    return [f"{symbol['module']}.{symbol['qualname']}"]


def _revision(report: dict[str, Any], symbol: dict[str, Any]) -> str:
    return report["base"] if symbol["change"] == "deleted" else report["head"]


def render_checklist(report: dict[str, Any]) -> str:
    items = (
        report["checklist"]
        if report["files"]
        else ["No files changed between these revisions."]
    )
    return "\n".join(["## Reviewer checklist", "", *items]) + "\n"


def render_terminal(report: dict[str, Any]) -> str:
    repo = Path(report["repo"]).name
    lines = [f"Review risk for {repo} ({report['base']} → {report['head']})"]
    if not report["files"]:
        return lines[0] + "\nNo files changed between these revisions.\n"

    lines.extend(["", f"Ranked risks ({len(report['risks'])})"])
    if not report["risks"]:
        lines.append("No changed Python symbols to rank.")
    for rank, risk in enumerate(report["risks"], 1):
        symbol = risk["symbol"]
        revision = _revision(report, symbol)
        lines.extend(
            [
                f"{rank}. {_symbol_name(symbol)} — Risk {risk['score']}",
                f"   {symbol['change']} {symbol['kind']} · {symbol['path']}:{symbol['lineno']} ({revision})",
            ]
        )
        for caller in risk["callers"]:
            lines.append(
                f"   Caller  {_caller_name(caller)} · {caller['path']}:{caller['line']} [{caller['confidence']}]"
            )
        if risk["importers"]:
            locations = [f"{item['path']}:{item['line']}" for item in risk["importers"]]
            lines.append("   Module importers  " + ", ".join(locations))
        if risk["public_api"]:
            lines.append("   Public API  " + ", ".join(_public_names(risk)))
        if risk["missing_tests"]:
            lines.append("   Missing nearby tests")
        elif risk["nearby_tests"]:
            lines.append("   Nearby tests  " + ", ".join(risk["nearby_tests"]))

    lines.extend(["", f"Changed files ({len(report['files'])})"])
    for file in report["files"]:
        names = ", ".join(_symbol_name(symbol) for symbol in file["symbols"])
        suffix = f" · {names}" if names else ""
        lines.append(
            f"  {file['status']} {file['path']} (+{file['added']}/-{file['deleted']}){suffix}"
        )
        lines.extend(f"    {error}" for error in file["errors"])
    lines.extend(["", render_checklist(report).rstrip()])
    return "\n".join(lines) + "\n"


_STYLE = """
:root { color: #172a3c; font: 1rem/1.5 'DM Sans', system-ui, sans-serif; }
body { max-width: 62rem; margin: auto; padding: 1.25rem; overflow-wrap: anywhere; }
header { border-bottom: 2px solid #13877b; }
nav { display: flex; gap: 1rem; margin: .75rem 0; }
h1, h2, h3 { line-height: 1.25; }
h2 { margin-top: 2rem; }
a { color: #1557a6; }
a:focus-visible, input:focus-visible { outline: 2px solid #1557a6; outline-offset: 2px; }
code { font: .92em/1.5 'IBM Plex Mono', ui-monospace, monospace; }
pre { margin: .4rem 0; padding: .65rem; white-space: pre-wrap; background: #f0f4f7; }
.risks { padding-left: 2rem; }
.risks > li, .sites > li { border-top: 1px solid #d7e0e8; padding: .5rem .75rem; }
h3, p, dl { margin: .45rem 0; }
.score, .context { color: #445b70; }
.score { margin-left: .5rem; font-size: .85em; }
dl { display: grid; grid-template-columns: max-content 1fr; gap: .2rem 1rem; }
dt { font-weight: 600; }
dd { margin: 0; }
.missing { color: #8b4100; }
.sites, .checks { list-style: none; padding: 0; }
.checks li, .files li { margin: .35rem 0; }
:target { background: #fff5df; scroll-margin-top: 1rem; }
@media (max-width: 34rem) { dl { display: block; } dd { margin-bottom: .35rem; } }
"""


def render_html(report: dict[str, Any]) -> str:
    repo = escape(Path(report["repo"]).name)
    parts = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>Review risk for {repo} · Codebase Atlas</title><style>{_STYLE}</style></head><body>",
        f"<header><h1>Review risk for {repo}</h1>",
        f"<p><code>{escape(report['base'])}</code> → <code>{escape(report['head'])}</code></p>",
    ]
    if not report["files"]:
        return "\n".join(
            [
                *parts,
                "</header><main><p>No files changed between these revisions.</p></main></body></html>",
                "",
            ]
        )

    risks = report["risks"]
    parts.extend(
        [
            '<nav aria-label="Report sections"><a href="#risks">Ranked risks</a>',
            '<a href="#changed-files">Changed files</a><a href="#checklist">Checklist</a></nav></header><main>',
        ]
    )
    parts.append(f'<section id="risks"><h2>Ranked risks ({len(risks)})</h2>')
    if not risks:
        parts.append("<p>No changed Python symbols to rank.</p>")
    parts.append('<ol class="risks">')
    risk_ids = {}
    sites = []
    for index, risk in enumerate(risks):
        symbol = risk["symbol"]
        risk_id = f"risk-{index}"
        risk_ids[symbol["id"], symbol["change"]] = risk_id
        name = escape(_symbol_name(symbol))
        revision = escape(_revision(report, symbol))
        location = f"<code>{escape(symbol['path'])}:{symbol['lineno']}</code>"
        parts.extend(
            [
                f'<li id="{risk_id}"><h3><code>{name}</code> <span class="score">Risk {risk["score"]}</span></h3>',
                f'<p class="context">{escape(symbol["change"])} {escape(symbol["kind"])} · {location} ({revision})</p><dl>',
            ]
        )

        links = []
        for caller_index, caller in enumerate(risk["callers"]):
            site_id = f"caller-{index}-{caller_index}"
            caller_name = escape(_caller_name(caller))
            confidence = escape(caller["confidence"])
            links.append(
                f'<a href="#{site_id}"><code>{caller_name}</code></a> ({confidence})'
            )
            sites.extend(
                [
                    f'<li id="{site_id}"><h3><code>{caller_name}</code> → <a href="#{risk_id}"><code>{name}</code></a></h3>',
                    f'<p class="context"><code>{escape(caller["path"])}:{caller["line"]}</code> ({revision}) · {confidence} call</p>',
                    f"<pre><code>{escape(caller['source'])}</code></pre></li>",
                ]
            )
        if links:
            parts.append(
                f"<dt>Impacted callers ({len(links)})</dt><dd>{', '.join(links)}</dd>"
            )
        if risk["importers"]:
            importers = [
                f"<code>{escape(item['path'])}:{item['line']}</code>"
                for item in risk["importers"]
            ]
            parts.append(f"<dt>Module importers</dt><dd>{', '.join(importers)}</dd>")
        if risk["public_api"]:
            names = [f"<code>{escape(entry)}</code>" for entry in _public_names(risk)]
            parts.append(f"<dt>Public API</dt><dd>{', '.join(names)}</dd>")
        if risk["missing_tests"]:
            parts.append('<dt>Nearby tests</dt><dd class="missing">None found</dd>')
        elif risk["nearby_tests"]:
            tests = [f"<code>{escape(test)}</code>" for test in risk["nearby_tests"]]
            parts.append(f"<dt>Nearby tests</dt><dd>{', '.join(tests)}</dd>")
        parts.append("</dl></li>")
    parts.append("</ol></section>")

    parts.append(
        f'<section id="changed-files"><h2>Changed files ({len(report["files"])})</h2><ul class="files">'
    )
    for file in report["files"]:
        parts.append(
            f"<li><code>{escape(file['status'])} {escape(file['path'])}</code> (+{file['added']}/-{file['deleted']})"
        )
        links = []
        for symbol in file["symbols"]:
            risk_id = risk_ids[symbol["id"], symbol["change"]]
            links.append(
                f'<a href="#{risk_id}"><code>{escape(_symbol_name(symbol))}</code></a>'
            )
        if links:
            parts.append(" · " + ", ".join(links))
        parts.extend(f"<p>{escape(error)}</p>" for error in file["errors"])
        parts.append("</li>")
    parts.append("</ul></section>")
    if sites:
        parts.extend(
            [
                '<section id="caller-locations"><h2>Caller locations</h2><ul class="sites">',
                *sites,
                "</ul></section>",
            ]
        )

    parts.append(
        '<section id="checklist"><h2>Reviewer checklist</h2><ul class="checks">'
    )
    for item in report["checklist"]:
        label = escape(item.removeprefix("- [ ] "))
        label = re.sub(r"`([^`]+)`", r"<code>\1</code>", label)
        parts.append(f'<li><label><input type="checkbox"> {label}</label></li>')
    parts.extend(["</ul></section></main></body></html>", ""])
    return "\n".join(parts)
