from __future__ import annotations

import html
import json
from typing import Any


def render_mermaid(database_map: dict[str, Any]) -> str:
    models = database_map.get("models", [])
    ids = {model["id"]: f"model_{number}" for number, model in enumerate(models)}
    lines = ["flowchart LR"]
    for model in models:
        columns = []
        for column in model.get("columns", []):
            flags = []
            if column.get("primary_key"):
                flags.append("PK")
            if column.get("foreign_key"):
                flags.append("FK")
            if column.get("nullable") is False:
                flags.append("required")
            suffix = f" ({', '.join(flags)})" if flags else ""
            columns.append(f"{column['name']}{suffix}")
        label = "<br/>".join(
            html.escape(value, quote=True)
            for value in [model.get("table") or model["name"], *columns]
        )
        lines.append(f'  {ids[model["id"]]}["{label}"]')

    unresolved = {}
    for relation in database_map.get("relationships", []):
        source = ids.get(relation.get("from"))
        target = ids.get(relation.get("to"))
        label = relation.get("target") or relation.get("name") or "unresolved"
        label = html.escape(str(label), quote=True).replace("|", "&#124;")
        if source and target and relation.get("resolved"):
            lines.append(f"  {source} -->|{label}| {target}")
            continue
        if source:
            key = (source, str(label))
            if key not in unresolved:
                unresolved[key] = f"unresolved_{len(unresolved)}"
                lines.append(f'  {unresolved[key]}["UNRESOLVED: {label}"]')
            lines.append(f"  {source} -.->|UNRESOLVED| {unresolved[key]}")
    return "\n".join(lines) + "\n"


def render_html(database_map: dict[str, Any], source_root: str = ".") -> str:
    data = {**database_map, "source_root": source_root}
    encoded = (
        json.dumps(data, ensure_ascii=True)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    title = html.escape(str(database_map.get("project") or "Database map"))
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Atlas database map</title>
<style>
:root{{color-scheme:light;--ink:#1e2a32;--muted:#637381;--line:#d9e2e8;--accent:#167c72;--surface:#fff;--canvas:#f4f7f8}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--canvas);color:var(--ink);font:15px/1.5 system-ui,sans-serif}}
header{{padding:18px 28px;background:#fff;border-bottom:1px solid var(--line);font-size:13px;font-weight:700;letter-spacing:.12em}}
header span{{color:var(--muted);font-weight:500}}main{{max-width:1440px;margin:auto;padding:28px}}
h1{{margin:0;font-size:30px;letter-spacing:-.03em}}.intro{{display:flex;justify-content:space-between;align-items:end;gap:24px;margin-bottom:22px}}
.intro p{{margin:5px 0 0;color:var(--muted)}}.search{{width:min(380px,100%);padding:11px 13px;border:1px solid var(--line);border-radius:8px;font:inherit}}
.layout{{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(300px,.8fr);gap:18px;align-items:start}}
.diagram,.details{{background:var(--surface);border:1px solid var(--line);border-radius:12px;overflow:hidden}}
.panel-head{{padding:14px 18px;border-bottom:1px solid var(--line);font-weight:650}}
#diagram{{display:block;width:100%;min-height:340px;background:linear-gradient(#fff,#fbfcfd)}}
.node rect{{fill:#fff;stroke:#b9cbd2;stroke-width:1.5}}.node.selected rect{{stroke:var(--accent);stroke-width:3;fill:#f1fbf8}}.node{{cursor:pointer}}
.node-title{{font:600 14px system-ui,sans-serif;fill:var(--ink)}}.node-meta{{font:11px system-ui,sans-serif;fill:var(--muted)}}
.edge{{fill:none;stroke:#738c96;stroke-width:1.6;marker-end:url(#arrow)}}.edge.unresolved{{stroke:#b97842;stroke-dasharray:5 4}}
.entity-list{{display:grid;gap:9px;padding:14px;max-height:52vh;overflow:auto}}.entity{{border:1px solid var(--line);border-radius:8px;padding:10px 12px;text-align:left;background:#fff;color:inherit;cursor:pointer;font:inherit}}
.entity:hover,.entity.active{{border-color:var(--accent);background:#f1fbf8}}.entity strong,.entity small{{display:block}}.entity small{{color:var(--muted)}}
.details-body{{padding:18px}}.details-body h2{{margin:0 0 3px;font-size:20px}}.meta{{color:var(--muted);font-size:13px}}
.columns{{border-collapse:collapse;width:100%;margin:15px 0}}.columns th,.columns td{{padding:7px 5px;border-bottom:1px solid #e9eef0;text-align:left;font-size:13px}}
.columns th{{color:var(--muted);font-weight:600}}a{{color:#126b66}}.relation{{padding:9px 0;border-top:1px solid #e9eef0}}.relation small{{display:block;color:var(--muted)}}.empty{{padding:22px;color:var(--muted)}}
@media(max-width:900px){{.layout{{grid-template-columns:1fr}}.intro{{align-items:start;flex-direction:column}}.entity-list{{max-height:280px}}}}
</style>
</head>
<body><header>ATLAS <span>/ database map</span></header><main>
<section class="intro"><div><h1>{title}</h1><p>Models, columns, and declared relationships</p></div><input id="search" class="search" type="search" placeholder="Search models, columns, or relationships" aria-label="Search database entities"></section>
<div class="layout"><section class="diagram" aria-label="Database relationship diagram"><div class="panel-head">Relationship diagram</div><svg id="diagram" role="img" aria-label="Database entities and relationships"></svg></section>
<section class="details"><div class="panel-head">Entities</div><nav id="entities" class="entity-list" aria-label="Database entities"></nav><div id="details" class="details-body"><p class="empty">Select a model to inspect its columns and source declarations.</p></div></section></div>
</main><script id="database-map-data" type="application/json">{encoded}</script>
<script>
(() => {{
  const data = JSON.parse(document.getElementById('database-map-data').textContent);
  const entities = document.getElementById('entities');
  const details = document.getElementById('details');
  const search = document.getElementById('search');
  const svg = document.getElementById('diagram');
  const ns = 'http://www.w3.org/2000/svg';
  let selected = null;
  const models = data.models || [];
  const byId = new Map(models.map((model) => [model.id, model]));
  const sourceLink = (path, line) => data.source_root.replace(/\\/$/, '') + '/' + path.split('/').map(encodeURIComponent).join('/') + '#L' + line;
  const el = (tag, text, className) => {{ const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (className) node.className = className; return node; }};
  function renderDetails(model) {{
    selected = model.id;
    details.replaceChildren();
    const heading = el('h2', model.table || model.name);
    details.append(heading, el('div', model.name + ' · ' + model.framework, 'meta'));
    const modelLink = el('a', model.path + ':' + model.lineno);
    modelLink.href = sourceLink(model.path, model.lineno);
    modelLink.target = '_blank'; modelLink.rel = 'noopener';
    details.append(modelLink);
    const table = el('table', undefined, 'columns');
    const header = el('tr');
    ['Column', 'Type', 'Properties'].forEach((value) => header.append(el('th', value)));
    table.append(header);
    for (const column of model.columns || []) {{
      const row = el('tr');
      const name = el('td'); const link = el('a', column.name); link.href = sourceLink(column.path, column.lineno); link.target = '_blank'; link.rel = 'noopener'; name.append(link);
      const flags = [column.primary_key ? 'PK' : '', column.foreign_key ? 'FK ' + column.foreign_key : '', column.nullable === false ? 'required' : column.nullable === true ? 'nullable' : ''];
      row.append(name, el('td', column.type || '—'), el('td', flags.filter(Boolean).join(' · ') || '—'));
      table.append(row);
    }}
    details.append(table, el('h3', 'Relationships'));
    const related = (data.relationships || []).filter((item) => item.from === model.id);
    if (!related.length) details.append(el('p', 'No explicit relationships.', 'meta'));
    for (const relation of related) {{
      const row = el('div', undefined, 'relation');
      const target = byId.get(relation.to);
      row.append(el('strong', relation.name || relation.target || 'relationship'));
      row.append(el('small', (relation.kind || 'relationship') + ' → ' + (target ? target.table || target.name : 'UNRESOLVED: ' + (relation.target || 'dynamic target'))));
      const link = el('a', relation.path + ':' + relation.lineno); link.href = sourceLink(relation.path, relation.lineno); link.target = '_blank'; link.rel = 'noopener';
      row.append(link); details.append(row);
    }}
    draw();
  }}
  function draw() {{
    const query = search.value.trim().toLowerCase();
    const visible = models.filter((model) => {{
      const relationships = (data.relationships || []).filter((item) => item.from === model.id).map((item) => item.target || item.name).join(' ');
      return !query || [model.name, model.table, model.path, ...((model.columns || []).map((item) => item.name)), relationships].join(' ').toLowerCase().includes(query);
    }});
    entities.replaceChildren();
    visible.forEach((model) => {{
      const button = el('button', undefined, 'entity' + (selected === model.id ? ' active' : ''));
      button.type = 'button'; button.append(el('strong', model.table || model.name)); button.append(el('small', model.name + ' · ' + model.path + ':' + model.lineno));
      button.addEventListener('click', () => renderDetails(model)); entities.append(button);
    }});
    svg.replaceChildren();
    const width = 660, boxWidth = 270, boxHeight = 115, gapX = 46, gapY = 48, columns = 2;
    const positions = new Map(visible.map((model, index) => [model.id, {{ x: 24 + (index % columns) * (boxWidth + gapX), y: 26 + Math.floor(index / columns) * (boxHeight + gapY) }}]));
    const rows = Math.ceil(visible.length / columns);
    svg.setAttribute('viewBox', '0 0 ' + width + ' ' + Math.max(340, 30 + rows * (boxHeight + gapY)));
    const defs = document.createElementNS(ns, 'defs');
    const marker = document.createElementNS(ns, 'marker'); marker.setAttribute('id', 'arrow'); marker.setAttribute('viewBox', '0 0 10 10'); marker.setAttribute('refX', '9'); marker.setAttribute('refY', '5'); marker.setAttribute('markerWidth', '6'); marker.setAttribute('markerHeight', '6'); marker.setAttribute('orient', 'auto');
    const arrow = document.createElementNS(ns, 'path'); arrow.setAttribute('d', 'M 0 0 L 10 5 L 0 10 z'); arrow.setAttribute('fill', '#738c96'); marker.append(arrow); defs.append(marker); svg.append(defs);
    for (const relation of data.relationships || []) {{
      const start = positions.get(relation.from); const end = positions.get(relation.to);
      if (!start || !end) continue;
      const path = document.createElementNS(ns, 'path'); path.setAttribute('class', 'edge' + (relation.resolved ? '' : ' unresolved'));
      const sx = start.x + boxWidth / 2, sy = start.y + boxHeight, ex = end.x + boxWidth / 2, ey = end.y;
      path.setAttribute('d', 'M ' + sx + ' ' + sy + ' C ' + sx + ' ' + (sy + 30) + ', ' + ex + ' ' + (ey - 30) + ', ' + ex + ' ' + ey); svg.append(path);
    }}
    for (const model of visible) {{
      const point = positions.get(model.id); const group = document.createElementNS(ns, 'g'); group.setAttribute('class', 'node' + (selected === model.id ? ' selected' : '')); group.setAttribute('transform', 'translate(' + point.x + ',' + point.y + ')'); group.setAttribute('tabindex', '0'); group.setAttribute('role', 'button'); group.setAttribute('aria-label', 'Select ' + model.table);
      const rect = document.createElementNS(ns, 'rect'); rect.setAttribute('width', boxWidth); rect.setAttribute('height', boxHeight); rect.setAttribute('rx', '9'); group.append(rect);
      const title = document.createElementNS(ns, 'text'); title.setAttribute('class', 'node-title'); title.setAttribute('x', '12'); title.setAttribute('y', '23'); title.textContent = model.table || model.name; group.append(title);
      const meta = document.createElementNS(ns, 'text'); meta.setAttribute('class', 'node-meta'); meta.setAttribute('x', '12'); meta.setAttribute('y', '42'); meta.textContent = model.framework + ' · ' + model.columns.length + ' columns'; group.append(meta);
      (model.columns || []).slice(0, 3).forEach((column, index) => {{ const item = document.createElementNS(ns, 'text'); item.setAttribute('class', 'node-meta'); item.setAttribute('x', '12'); item.setAttribute('y', String(65 + index * 16)); item.textContent = (column.primary_key ? '🔑 ' : '') + column.name + (column.foreign_key ? ' → ' + column.foreign_key : ''); group.append(item); }});
      group.addEventListener('click', () => renderDetails(model)); group.addEventListener('keydown', (event) => {{ if (event.key === 'Enter' || event.key === ' ') {{ event.preventDefault(); renderDetails(model); }} }}); svg.append(group);
    }}
    if (!visible.length) entities.append(el('div', 'No database models match this search.', 'empty'));
  }}
  search.addEventListener('input', draw);
  if (models.length) renderDetails(models[0]); else {{ entities.append(el('p', 'No supported database model declarations found.', 'empty')); draw(); }}
}})();
</script></body></html>
"""
