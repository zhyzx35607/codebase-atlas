"""Static caller and callee reports for Python functions."""

from __future__ import annotations

import html
import json
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from codebase_atlas.indexer import _read_atlas_index, index_project


def _node(symbol: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": symbol["id"],
        "name": symbol["name"],
        "qualname": symbol["qualname"],
        "module": symbol["module"],
        "path": symbol["path"],
        "line": symbol["lineno"],
        "end_line": symbol["end_lineno"],
        "source": symbol["source"],
    }


def _module_node(module: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": module["id"],
        "name": "<module>",
        "qualname": "<module>",
        "module": module["id"],
        "path": module["path"],
        "line": 1,
        "end_line": 1,
        "source": module.get("source", ""),
    }


def _find_symbol(
    data: dict[str, Any], query: str | None, file: str | None, line: int | None
) -> dict[str, Any]:
    functions = [
        item
        for item in data["symbols"]
        if item["kind"] == "function" and item["path"].endswith(".py")
    ]
    if file is not None:
        if line is None or line < 1:
            raise ValueError("--file 必须同时提供大于 0 的 --line")
        path = Path(file).expanduser()
        root_path = Path(data["root_path"]).resolve()
        candidate = path if path.is_absolute() else root_path / path
        try:
            path = candidate.resolve().relative_to(root_path)
        except ValueError as error:
            raise ValueError(f"文件不在项目目录中：{file}") from error
        normalized = path.as_posix()
        matches = [
            item
            for item in functions
            if item["path"] == normalized
            and item["start_lineno"] <= line <= item["end_lineno"]
        ]
        if not matches:
            raise ValueError(f"{normalized}:{line} 不在任何 Python 函数中")
        matches.sort(key=lambda item: item["end_lineno"] - item["start_lineno"])
        if len(matches) > 1 and (
            matches[0]["end_lineno"] - matches[0]["start_lineno"]
            == matches[1]["end_lineno"] - matches[1]["start_lineno"]
        ):
            raise ValueError(f"{normalized}:{line} 对应多个函数，请使用 --symbol 指定")
        return matches[0]

    assert query is not None

    def names(item: dict[str, Any]) -> set[str]:
        return {
            item["id"],
            item["name"],
            item["qualname"],
            f"{item['module']}.{item['qualname']}",
        }

    matched = [item for item in functions if query in names(item)]
    if not matched:
        folded_query = query.casefold()
        matched = [
            item
            for item in functions
            if folded_query in {value.casefold() for value in names(item)}
        ]
    if not matched:
        raise ValueError(f"未找到函数：{query}（项目：{data['root']}）")
    if len(matched) > 1:
        choices = "、".join(
            f"{item['module']}.{item['qualname']}（{item['path']}:{item['lineno']}）"
            for item in matched[:8]
        )
        raise ValueError(f"函数名 {query!r} 有歧义，请使用限定名：{choices}")
    return matched[0]


def _unresolved_reason(
    reference: dict[str, Any], functions: list[dict[str, Any]]
) -> str:
    target = reference["target"]
    final_name = target.rsplit(".", 1)[-1]
    same_name = [item for item in functions if item["name"] == final_name]
    if len(same_name) > 1:
        return "项目中存在多个同名目标，无法唯一确定"
    if target.startswith(("self.", "cls.")) or "." in target:
        return "方法派发或属性调用无法静态确定"
    return "动态调用或外部调用，无法静态解析"


def analyze(
    project: str | Path,
    *,
    index_path: str | Path | None = None,
    root_path: str | Path | None = None,
    symbol: str | None = None,
    file: str | None = None,
    line: int | None = None,
    direction: str = "both",
    depth: int = 2,
) -> dict[str, Any]:
    """Find a function and its statically resolved callers or callees.

    ``index_path`` may name an Atlas output directory or its ``index.json``
    file. ``root_path`` selects the source tree represented by that index and
    is used to resolve absolute file queries.
    """
    if (symbol is None) == (file is None):
        raise ValueError("请在 --symbol 与 --file/--line 之间选择一种查询方式")
    if file is None and line is not None:
        raise ValueError("提供 --line 时必须同时提供 --file")
    if direction not in {"incoming", "outgoing", "both"}:
        raise ValueError("--direction 必须是 incoming、outgoing 或 both")
    if depth < 1:
        raise ValueError("--depth 必须大于 0")

    project_path = Path(project).expanduser().resolve()
    source_root = Path(root_path).expanduser().resolve() if root_path else project_path
    if index_path is None:
        data = index_project(project_path)
    else:
        _, _, data = _read_atlas_index(index_path)
    data["root_path"] = str(source_root)
    root = _find_symbol(data, symbol, file, line)
    symbols = {item["id"]: item for item in data["symbols"]}
    modules_by_path = {item["path"]: item for item in data.get("modules", [])}
    functions = [
        item
        for item in data["symbols"]
        if item["kind"] == "function" and item["path"].endswith(".py")
    ]
    function_ids = {item["id"] for item in functions}
    root_node = _node(root)
    by_node = {root_node["id"]: root_node}
    outgoing: dict[str, list[dict[str, Any]]] = defaultdict(list)
    incoming: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unresolved_refs: list[dict[str, Any]] = []

    for reference in data["references"]:
        if reference.get("kind") != "call":
            continue
        caller_id = reference.get("from")
        target_id = reference.get("to")
        target = symbols.get(target_id)
        is_static = (
            reference.get("resolved") and reference.get("confidence") == "static"
        )
        if is_static and caller_id is None:
            module = modules_by_path.get(reference.get("path"))
            if not module or not target or target_id not in function_ids:
                continue
            caller = by_node.setdefault(module["id"], _module_node(module))
            callee = by_node.setdefault(target_id, _node(target))
            source = reference.get(
                "call_source", reference.get("source", reference["target"])
            )
            incoming[target_id].append(
                {
                    "caller": caller,
                    "callee": callee,
                    "path": reference["path"],
                    "line": reference["line"],
                    "source": source,
                    "confidence": "static",
                }
            )
            continue
        if is_static and (
            caller_id not in symbols
            or not target
            or caller_id not in function_ids
            or target_id not in function_ids
        ):
            continue
        if is_static:
            caller = by_node.setdefault(caller_id, _node(symbols[caller_id]))
            callee = by_node.setdefault(target_id, _node(target))
            source = reference.get(
                "call_source", reference.get("source", reference["target"])
            )
            edge = {
                "caller": caller,
                "callee": callee,
                "path": reference["path"],
                "line": reference["line"],
                "source": source,
                "confidence": "static",
            }
            outgoing[caller_id].append(edge)
            incoming[target_id].append(edge)
        else:
            unresolved_refs.append(reference)

    def traverse(graph: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
        edges: list[dict[str, Any]] = []
        visited = {root["id"]}
        queue = deque([(root["id"], 0)])
        while queue:
            current, distance = queue.popleft()
            if distance >= depth:
                continue
            for edge in graph.get(current, []):
                neighbor = (
                    edge["caller"]["id"] if graph is incoming else edge["callee"]["id"]
                )
                edges.append({**edge, "depth": distance + 1})
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append((neighbor, distance + 1))
        return sorted(
            edges,
            key=lambda item: (
                item["depth"],
                item["path"],
                item["line"],
                item["caller"]["id"],
            ),
        )

    callers = traverse(incoming) if direction in {"incoming", "both"} else []
    callees = traverse(outgoing) if direction in {"outgoing", "both"} else []

    unresolved = []
    for reference in unresolved_refs:
        caller_id = reference.get("from")
        caller = symbols.get(caller_id)
        if caller_id != root["id"] or not caller:
            continue
        unresolved.append(
            {
                "caller": by_node.setdefault(caller_id, _node(caller)),
                "target": reference["target"],
                "path": reference["path"],
                "line": reference["line"],
                "source": reference.get(
                    "call_source", reference.get("source", reference["target"])
                ),
                "reason": _unresolved_reason(reference, functions),
            }
        )
    unresolved.sort(key=lambda item: (item["path"], item["line"], item["target"]))

    return {
        "project": data["root"],
        "symbol": root_node,
        "direction": direction,
        "depth": depth,
        "callers": callers,
        "callees": callees,
        "unresolved": unresolved,
    }


def analyze_path(
    project: str | Path,
    *,
    from_symbol: str | None = None,
    to_symbol: str | None = None,
    from_file: str | Path | None = None,
    from_line: int | None = None,
    to_file: str | Path | None = None,
    to_line: int | None = None,
    index_path: str | Path | None = None,
    root_path: str | Path | None = None,
    max_depth: int = 8,
    max_paths: int = 20,
) -> dict[str, Any]:
    """Find bounded simple paths between two Python functions.

    Only call references resolved with static confidence are included as graph
    edges. ``index_path`` may name an Atlas output directory or its
    ``index.json`` file. ``root_path`` selects the source tree represented by
    that index for absolute file queries.
    """

    def validate_endpoint(
        label: str,
        symbol: str | None,
        file: str | Path | None,
        line: int | None,
    ) -> None:
        if (symbol is None) == (file is None):
            raise ValueError(
                f"請為 {label} 端點在符號查詢與文件/行號查詢之間選擇一種方式"
            )
        if file is not None and (line is None or line < 1):
            raise ValueError(f"{label} 端點按文件查詢時必須提供大於 0 的行號")
        if file is None and line is not None:
            raise ValueError(f"{label} 端點提供行號時必須同時提供文件")

    validate_endpoint("起点", from_symbol, from_file, from_line)
    validate_endpoint("终点", to_symbol, to_file, to_line)
    if max_depth < 1:
        raise ValueError("--max-depth 必须大于 0")
    if max_paths < 1:
        raise ValueError("--max-paths 必须大于 0")

    project_path = Path(project).expanduser().resolve()
    source_root = Path(root_path).expanduser().resolve() if root_path else project_path
    if index_path is None:
        data = index_project(project_path)
    else:
        _, _, data = _read_atlas_index(index_path)
    data["root_path"] = str(source_root)

    start = _find_symbol(
        data, from_symbol, str(from_file) if from_file else None, from_line
    )
    goal = _find_symbol(data, to_symbol, str(to_file) if to_file else None, to_line)
    symbols = {item["id"]: item for item in data["symbols"]}
    functions = [
        item
        for item in data["symbols"]
        if item["kind"] == "function" and item["path"].endswith(".py")
    ]
    function_ids = {item["id"] for item in functions}
    nodes = {item["id"]: _node(item) for item in functions}
    outgoing: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unresolved_by_caller: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for reference in data["references"]:
        if reference.get("kind") != "call":
            continue
        caller_id = reference.get("from")
        target_id = reference.get("to")
        caller = symbols.get(caller_id)
        target = symbols.get(target_id)
        is_static = (
            reference.get("resolved") is True
            and reference.get("confidence") == "static"
        )
        if (
            is_static
            and caller_id in function_ids
            and target_id in function_ids
            and caller is not None
            and target is not None
        ):
            source = reference.get(
                "call_source", reference.get("source", reference["target"])
            )
            outgoing[caller_id].append(
                {
                    "caller": nodes[caller_id],
                    "callee": nodes[target_id],
                    "path": reference["path"],
                    "line": reference["line"],
                    "source": source,
                    "confidence": "static",
                }
            )
            continue

        if caller_id not in function_ids or caller is None:
            continue
        reason = (
            "启发式匹配不作为已确认的静态调用边"
            if reference.get("resolved") and reference.get("confidence") == "heuristic"
            else (
                "调用目标不是可跟踪的 Python 函数"
                if reference.get("resolved")
                else _unresolved_reason(reference, functions)
            )
        )
        unresolved_by_caller[caller_id].append(
            {
                "caller": nodes[caller_id],
                "target": reference["target"],
                "path": reference["path"],
                "line": reference["line"],
                "source": reference.get(
                    "call_source", reference.get("source", reference["target"])
                ),
                "confidence": reference.get("confidence", "unresolved"),
                "reason": reason,
            }
        )

    def edge_key(edge: dict[str, Any]) -> tuple[str, int, str, str, str]:
        return (
            edge["path"],
            edge["line"],
            edge["caller"]["id"],
            edge["callee"]["id"],
            edge["source"],
        )

    for edges in outgoing.values():
        edges.sort(key=edge_key)

    start_node = nodes[start["id"]]
    goal_node = nodes[goal["id"]]
    paths: list[dict[str, Any]] = []
    truncated = False
    # An explicit stack keeps even unusually large depth limits from relying on
    # Python's recursion limit. Per-path visited IDs make every route simple.
    stack: list[tuple[str, tuple[str, ...], tuple[dict[str, Any], ...]]] = [
        (start["id"], (start["id"],), ())
    ]
    while stack:
        current_id, path_node_ids, path_edges = stack.pop()
        if current_id == goal["id"]:
            if len(paths) == max_paths:
                truncated = True
                break
            paths.append(
                {
                    "nodes": [nodes[node_id] for node_id in path_node_ids],
                    "edges": list(path_edges),
                    "depth": len(path_edges),
                }
            )
            continue
        if len(path_edges) >= max_depth:
            continue
        visited = set(path_node_ids)
        for edge in reversed(outgoing.get(current_id, [])):
            next_id = edge["callee"]["id"]
            if next_id in visited:
                continue
            stack.append(
                (
                    next_id,
                    (*path_node_ids, next_id),
                    (*path_edges, edge),
                )
            )

    # Report unresolved calls in the statically reachable search area. These
    # may explain why a path is absent, but never become graph edges.
    distances = {start["id"]: 0}
    queue = deque([start["id"]])
    while queue:
        current_id = queue.popleft()
        distance = distances[current_id]
        if distance >= max_depth:
            continue
        for edge in outgoing.get(current_id, []):
            next_id = edge["callee"]["id"]
            if next_id not in distances:
                distances[next_id] = distance + 1
                queue.append(next_id)
    unresolved = [
        item
        for caller_id, items in unresolved_by_caller.items()
        if distances.get(caller_id, max_depth) < max_depth
        for item in items
    ]
    unresolved.sort(
        key=lambda item: (
            item["path"],
            item["line"],
            item["caller"]["id"],
            item["target"],
        )
    )

    found = bool(paths)
    if found and truncated:
        message = f"已找到至少 {max_paths} 条静态调用路径，结果受 --max-paths 限制。"
    elif found:
        message = f"找到 {len(paths)} 条静态调用路径。"
    elif unresolved:
        message = (
            "未找到完全静态解析的调用路径；搜索范围内有 "
            f"{len(unresolved)} 个未确认调用，未计入路径。"
        )
    else:
        message = f"未找到静态解析的调用路径（搜索深度上限：{max_depth}）。"

    return {
        "project": data["root"],
        "from": start_node,
        "to": goal_node,
        "max_depth": max_depth,
        "max_paths": max_paths,
        "paths": paths,
        "found": found,
        "message": message,
        "unresolved": unresolved,
    }


def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2) + "\n"


def _edge_text(edge: dict[str, Any], direction: str) -> str:
    related = edge["caller"] if direction == "incoming" else edge["callee"]
    return (
        f"  第 {edge['depth']} 层：{related['qualname']}（{related['path']}:{related['line']}）\n"
        f"    调用位置：{edge['path']}:{edge['line']}\n"
        f"    调用语句：{edge['source']}\n"
    )


def render_text(report: dict[str, Any]) -> str:
    symbol = report["symbol"]
    lines = [
        f"符号调用：{symbol['qualname']}",
        f"源码位置：{symbol['path']}:{symbol['line']}",
        f"方向：{report['direction']}；展开层数：{report['depth']}",
        "",
        "调用者（调用链终点为所选函数）：",
    ]
    lines.extend(_edge_text(edge, "incoming") for edge in report["callers"])
    if not report["callers"]:
        lines.append("  未发现可静态解析的调用者。")
    lines.extend(["", "被调用函数（调用链起点为所选函数）："])
    lines.extend(_edge_text(edge, "outgoing") for edge in report["callees"])
    if not report["callees"]:
        lines.append("  未发现可静态解析的被调用函数。")
    lines.extend(["", "动态或未解析调用（不会计入调用边）："])
    for item in report["unresolved"]:
        lines.append(
            f"  {item['caller']['qualname']} → {item['target']}（{item['path']}:{item['line']}）：{item['reason']}"
        )
        lines.append(f"    调用语句：{item['source']}")
    if not report["unresolved"]:
        lines.append("  无。")
    return "\n".join(lines) + "\n"


def render_path_text(report: dict[str, Any]) -> str:
    """Render a bounded static call-path report for a terminal."""
    start, goal = report["from"], report["to"]
    lines = [
        f"符号调用路径：{start['qualname']} → {goal['qualname']}",
        f"起点：{start['path']}:{start['line']}",
        f"终点：{goal['path']}:{goal['line']}",
        f"最大深度：{report['max_depth']}；最多路径数：{report['max_paths']}",
        report["message"],
        "",
    ]
    for index, path in enumerate(report["paths"], start=1):
        lines.append(f"路径 {index}（{path['depth']} 层）:")
        first = path["nodes"][0]
        lines.append(f"  {first['qualname']}（{first['path']}:{first['line']}）")
        for edge in path["edges"]:
            callee = edge["callee"]
            lines.append(
                f"    -- {edge['source']}（{edge['path']}:{edge['line']}） -->"
            )
            lines.append(f"  {callee['qualname']}（{callee['path']}:{callee['line']}）")
    if not report["paths"]:
        lines.append("未发现满足限制的静态调用路径。")
    if report["unresolved"]:
        lines.extend(["", "搜索范围内的未确认调用（未计入路径）："])
        for item in report["unresolved"]:
            lines.append(
                f"  {item['caller']['qualname']} → {item['target']}"
                f"（{item['path']}:{item['line']}）：{item['reason']}"
            )
            lines.append(f"    调用语句：{item['source']}")
    return "\n".join(lines) + "\n"


def render_html(report: dict[str, Any], project_root: str | Path | None = None) -> str:
    """Render an offline, expandable two-level report with source inspection."""

    def esc(value: object) -> str:
        return html.escape(str(value), quote=True)

    nodes: dict[str, dict[str, Any]] = {report["symbol"]["id"]: report["symbol"]}
    call_sites: dict[str, dict[str, Any]] = {}
    for edge in [*report["callers"], *report["callees"]]:
        nodes[edge["caller"]["id"]] = edge["caller"]
        nodes[edge["callee"]["id"]] = edge["callee"]
    for item in report["unresolved"]:
        nodes[item["caller"]["id"]] = item["caller"]

    def href(node: dict[str, Any]) -> str:
        if project_root is None:
            return ""
        return (
            Path(project_root).expanduser().resolve() / node["path"]
        ).as_uri() + f"#L{node['line']}"

    def node_link(node: dict[str, Any]) -> str:
        destination = href(node)
        label = f"{node['qualname']}（{node['path']}:{node['line']}）"
        if not destination:
            return esc(label)
        return f'<a class="node-link" href="{esc(destination)}">{esc(label)}</a>'

    def call_site_link(edge: dict[str, Any]) -> str:
        call_site_id = f"call-site-{len(call_sites)}"
        destination = None
        if project_root is not None:
            destination = (
                Path(project_root).expanduser().resolve() / edge["path"]
            ).as_uri() + f"#L{edge['line']}"
        call_sites[call_site_id] = {
            "path": edge["path"],
            "line": edge["line"],
            "source": edge["source"],
            "href": destination,
        }
        return (
            f'<button class="call-site-link" type="button" data-call-site="{call_site_id}">'
            f"{esc(edge['path'])}:{edge['line']}</button>"
        )

    def edge_card(edge: dict[str, Any]) -> str:
        caller, callee = edge["caller"], edge["callee"]
        return (
            '<details class="edge"><summary>'
            f'<span class="edge-title">{node_link(caller)} → {node_link(callee)}</span>'
            f'<span class="meta">第 {edge["depth"]} 层 · {call_site_link(edge)}</span>'
            "</summary>"
            "<p>调用语句</p>"
            f'<pre class="call-source">{esc(edge["source"])}</pre>'
            '<button class="source-link" type="button" data-node="'
            f'{esc(caller["id"])}">查看调用方源码片段</button>'
            '<button class="source-link" type="button" data-node="'
            f'{esc(callee["id"])}">查看被调用函数片段</button></details>'
        )

    sections = []
    for key, title, direction in (
        ("callers", "调用者", "incoming"),
        ("callees", "被调用函数", "outgoing"),
    ):
        edges = report[key]
        parts = [f"<section><h2>{title}</h2>"]
        if not edges:
            parts.append('<p class="empty">没有可静态解析的调用关系。</p>')
        else:
            for depth in sorted({edge["depth"] for edge in edges}):
                layer = [edge for edge in edges if edge["depth"] == depth]
                if not layer:
                    continue
                parts.append(f"<h3>第 {depth} 层</h3>")
                parts.extend(edge_card(edge) for edge in layer)
        parts.append("</section>")
        sections.append("".join(parts))

    unresolved = ["<section><h2>所选函数中的动态或未解析调用</h2>"]
    if report["unresolved"]:
        unresolved.append(
            '<p class="notice">这些调用不构成已确认的项目内调用边；Atlas 不会按同名函数猜测目标。</p>'
        )
        for item in report["unresolved"]:
            unresolved.append(
                '<details class="unresolved"><summary>'
                f"{esc(item['caller']['qualname'])} → {esc(item['target'])}"
                f'<span class="meta">{call_site_link(item)} · {esc(item["reason"])}</span>'
                "</summary>"
                f'<pre class="call-source">{esc(item["source"])}</pre>'
                f'<button class="source-link" type="button" data-node="{esc(item["caller"]["id"])}">查看调用方源码</button>'
                "</details>"
            )
    else:
        unresolved.append('<p class="empty">没有未解析调用。</p>')
    unresolved.append("</section>")
    root = report["symbol"]
    node_json = (
        json.dumps(
            {key: {**value, "href": href(value)} for key, value in nodes.items()},
            ensure_ascii=True,
        )
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    call_site_json = (
        json.dumps(call_sites, ensure_ascii=True)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    root_url = href(root)
    source_link = (
        f'<a id="open-source" href="{esc(root_url)}">在项目中打开源码</a>'
        if root_url
        else '<span id="open-source">源码片段来自本次索引</span>'
    )
    script = """
(() => {
  const nodes = JSON.parse(document.getElementById('node-data').textContent);
  const callSites = JSON.parse(document.getElementById('call-site-data').textContent);
  const panel = document.getElementById('source-code');
  const title = document.getElementById('source-title');
  const location = document.getElementById('source-location');
  const link = document.getElementById('open-source');
  document.querySelectorAll('[data-node]').forEach((button) => button.addEventListener('click', () => {
    const node = nodes[button.dataset.node];
    if (!node) return;
    title.textContent = node.qualname;
    location.textContent = `${node.path}:${node.line}`;
    panel.textContent = node.source || '没有可用的源码片段';
    if (node.href) { link.href = node.href; link.hidden = false; }
    else link.hidden = true;
  }));
  document.querySelectorAll('[data-call-site]').forEach((button) => button.addEventListener('click', () => {
    const callSite = callSites[button.dataset.callSite];
    if (!callSite) return;
    title.textContent = '调用位置';
    location.textContent = `${callSite.path}:${callSite.line}`;
    panel.textContent = callSite.source || '没有可用的调用源码';
    if (callSite.href) { link.href = callSite.href; link.hidden = false; }
    else link.hidden = true;
  }));
})();
"""
    css = """
:root{color-scheme:light;--ink:#17253a;--muted:#586b82;--line:#d9e2ed;--blue:#155eef;--paper:#f6f8fb}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
header{padding:18px max(24px,calc((100vw - 1180px)/2));background:#10213a;color:white;font-weight:700}header span{color:#b9c8dc}
main{max-width:1180px;margin:32px auto;padding:0 24px}.heading{margin-bottom:26px}h1{font-size:32px;margin:4px 0}.meta,.location,.muted{color:var(--muted);font-size:14px}
.columns{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(320px,.8fr);gap:22px;align-items:start}.relations>section,.source{background:white;border:1px solid var(--line);border-radius:12px;padding:18px;margin-bottom:18px}
h2{font-size:20px;margin:0 0 12px}h3{font-size:15px;color:var(--muted);margin:20px 0 8px}.edge,.unresolved{border:1px solid var(--line);border-radius:8px;margin:8px 0;background:#fff;overflow:hidden}
summary{cursor:pointer;padding:12px;display:flex;gap:12px;justify-content:space-between;align-items:center;flex-wrap:wrap}.edge-title{font-weight:650}.node-link{color:var(--ink);text-decoration:none}.node-link:hover{text-decoration:underline;color:var(--blue)}.edge[open] summary,.unresolved[open] summary{border-bottom:1px solid var(--line)}
.call-source,#source-code{white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f6fa;padding:12px;border-radius:6px;font:13px/1.6 ui-monospace,SFMono-Regular,Consolas,monospace}details p{margin:12px 12px 4px;color:var(--muted);font-size:13px}.call-source{margin:8px 12px}.source-link,.call-site-link{margin:2px 12px 12px;border:0;background:transparent;color:var(--blue);cursor:pointer;font:inherit;text-decoration:underline}.call-site-link{margin:0;padding:0}
.notice{background:#fff8e8;border-left:3px solid #d89a22;padding:10px 12px;color:#664a15}.source{position:sticky;top:20px}.source a{color:var(--blue)}#source-code{min-height:160px;max-height:65vh;overflow:auto}.empty{color:var(--muted)}
@media(max-width:800px){.columns{grid-template-columns:1fr}.source{position:static}}
"""
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(root["qualname"])} · 符号调用</title><style>{css}</style></head><body>
<header>Codebase Atlas <span>/ Python 符号调用</span></header><main>
<div class="heading"><p class="muted">项目：{esc(report["project"])} · 调用方向：{esc(report["direction"])} · 最多展开 {report["depth"]} 层</p>
<h1>{esc(root["qualname"])}</h1><p class="location">{esc(root["path"])}:{root["line"]}</p></div>
<div class="columns"><div class="relations">{"".join(sections)}{"".join(unresolved)}</div>
<aside class="source"><h2 id="source-title">{esc(root["qualname"])}</h2><p id="source-location" class="muted">{esc(root["path"])}:{root["line"]}</p>
{source_link}<pre id="source-code">{esc(root["source"])}</pre></aside></div></main>
<script id="node-data" type="application/json">{node_json}</script><script id="call-site-data" type="application/json">{call_site_json}</script><script>{script}</script></body></html>
"""
