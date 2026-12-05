"""Symbol impact analysis and concise report renderers."""

from __future__ import annotations

import html
import json
from collections import defaultdict, deque
from pathlib import Path, PurePosixPath
from typing import Any

from codebase_atlas.indexer import index_project


def _is_test_path(path: str) -> bool:
    parts = PurePosixPath(path).parts
    filename = PurePosixPath(path).name.lower()
    return (
        any(part.lower() in {"test", "tests", "testing"} for part in parts[:-1])
        or filename.startswith("test")
        or filename.endswith(("_test.py", "_test.rs"))
    )


def _matches_symbol(symbol: dict[str, Any], query: str) -> bool:
    normalized = query.replace("::", ".")
    candidates = {
        symbol["id"],
        symbol["name"],
        symbol["qualname"],
        f"{symbol['module']}.{symbol['qualname']}",
        f"{symbol['module']}::{symbol['qualname'].replace('.', '::')}",
    }
    normalized_candidates = {candidate.replace("::", ".") for candidate in candidates}
    return normalized in candidates or normalized.casefold() in {
        candidate.casefold() for candidate in normalized_candidates
    }


def _find_symbol(
    data: dict[str, Any], query: str
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    symbols = [item for item in data["symbols"] if _matches_symbol(item, query)]
    if len(symbols) == 1:
        return symbols[0], None
    if len(symbols) > 1:
        choices = ", ".join(
            f"{item['module']}.{item['qualname']} ({item['path']}:{item['lineno']})"
            for item in symbols[:8]
        )
        raise ValueError(
            f"symbol {query!r} is ambiguous; choose a qualified name: {choices}"
        )

    routes = [
        route
        for route in data["routes"]
        if query
        in {
            route.get("id"),
            route.get("path"),
            route.get("path_expression"),
            route.get("handler_name"),
        }
    ]
    for route in routes:
        handler = next(
            (item for item in data["symbols"] if item["id"] == route["handler"]),
            None,
        )
        if handler:
            return handler, route
    raise ValueError(f"symbol {query!r} was not found in {data['root']}")


def _node(symbol: dict[str, Any], depth: int, confidence: str) -> dict[str, Any]:
    return {
        "id": symbol["id"],
        "name": symbol["name"],
        "qualname": symbol["qualname"],
        "kind": symbol["kind"],
        "module": symbol["module"],
        "path": symbol["path"],
        "line": symbol["lineno"],
        "depth": depth,
        "confidence": confidence,
        "language": symbol.get("language", "python"),
    }


def _scope_matches(scope: str, path: str) -> bool:
    is_test = _is_test_path(path)
    return scope == "all" or (scope == "tests") == is_test


def _walk(
    starts: set[str],
    graph: dict[str, list[tuple[str, dict[str, Any]]]],
    by_id: dict[str, dict[str, Any]],
    depth: int,
) -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    distances = {symbol_id: 0 for symbol_id in starts}
    queue = deque((symbol_id, 0) for symbol_id in sorted(starts))
    while queue:
        current, distance = queue.popleft()
        if distance >= depth:
            continue
        for neighbor, reference in graph.get(current, []):
            next_distance = distance + 1
            if neighbor in distances and distances[neighbor] <= next_distance:
                continue
            distances[neighbor] = next_distance
            node = _node(
                by_id[neighbor],
                next_distance,
                reference.get("confidence", "static"),
            )
            current_record = found.get(neighbor)
            if current_record is None or next_distance < current_record["depth"]:
                found[neighbor] = node
            queue.append((neighbor, next_distance))
    return sorted(
        found.values(),
        key=lambda item: (item["depth"], item["path"], item["line"], item["qualname"]),
    )


def _importers(
    data: dict[str, Any],
    root: dict[str, Any],
    by_id: dict[str, dict[str, Any]],
    starts: set[str],
    depth: int,
    scope: str,
) -> list[dict[str, Any]]:
    if depth == 0:
        return []

    target_ids = set(starts)
    for symbol in by_id.values():
        if symbol["id"] in starts:
            target_ids.add(symbol["id"])
        if symbol["module"] == root["module"] and symbol["qualname"].startswith(
            root["qualname"] + "."
        ):
            target_ids.add(symbol["id"])
        if (
            symbol["module"] == root["module"]
            and root["qualname"].startswith(symbol["qualname"] + ".")
            and symbol["kind"] == "class"
        ):
            target_ids.add(symbol["id"])

    records: dict[tuple[str, int, str], dict[str, Any]] = {}
    direct_modules: set[str] = set()

    def add_record(
        module: dict[str, Any], imported: dict[str, Any], distance: int
    ) -> None:
        imported_symbol = imported.get("symbol")
        target = by_id.get(imported_symbol) if imported_symbol else root
        alias = imported.get("alias") or imported.get("name") or imported.get("module")
        record = {
            "id": f"import:{module['name']}:{imported['line']}:{alias}",
            "name": str(alias),
            "qualname": module["name"],
            "kind": "importer",
            "module": module["name"],
            "path": module["path"],
            "line": imported["line"],
            "depth": distance,
            "confidence": "static",
            "language": module.get("language", "python"),
            "target": target["id"],
            "target_name": root["qualname"],
            "statement": imported.get("statement", "import"),
        }
        key = (module["path"], imported["line"], str(alias))
        previous = records.get(key)
        if previous is None or distance < previous["depth"]:
            records[key] = record

    for module in data["modules"]:
        for imported in module.get("imports", []):
            imported_symbol = imported.get("symbol")
            imported_module = imported.get("target")
            matches = imported_symbol in target_ids
            if not matches and imported_module == root["module"]:
                imported_name = imported.get("name")
                imports_module = imported.get("statement") == "import" or (
                    imported_module != imported.get("module")
                )
                matches = imports_module or imported_name in {
                    None,
                    "*",
                    root["qualname"].split(".", 1)[0],
                    root["name"],
                }
            if matches:
                direct_modules.add(module["name"])
                add_record(module, imported, 1)

    module_depths = {module_name: 1 for module_name in direct_modules}
    queue = deque(sorted(direct_modules))
    while queue:
        current_name = queue.popleft()
        current_depth = module_depths[current_name]
        if current_depth >= depth:
            continue
        for module in data["modules"]:
            for imported in module.get("imports", []):
                if imported.get("target") != current_name:
                    continue
                next_depth = current_depth + 1
                previous_depth = module_depths.get(module["name"])
                if previous_depth is not None and previous_depth <= next_depth:
                    continue
                module_depths[module["name"]] = next_depth
                add_record(module, imported, next_depth)
                queue.append(module["name"])

    return sorted(
        (item for item in records.values() if _scope_matches(scope, item["path"])),
        key=lambda item: (item["depth"], item["path"], item["line"], item["name"]),
    )


def _related_tests(
    data: dict[str, Any],
    related_ids: set[str],
    importers: list[dict[str, Any]],
    by_id: dict[str, dict[str, Any]],
    depth_by_id: dict[str, int],
) -> list[dict[str, Any]]:
    records: dict[tuple[str, int], dict[str, Any]] = {}
    for module in data["modules"]:
        if not _is_test_path(module["path"]):
            continue
        for reference in module.get("references", []):
            target_id = reference.get("to")
            if target_id not in related_ids:
                continue
            source = by_id.get(reference.get("from"))
            records[module["path"], reference["line"]] = {
                "name": source["name"] if source else "test reference",
                "qualname": source["qualname"] if source else module["name"],
                "path": module["path"],
                "line": reference["line"],
                "depth": depth_by_id.get(target_id, 1),
                "target": by_id[target_id]["qualname"],
            }
    for item in importers:
        if _is_test_path(item["path"]):
            records[item["path"], item["line"]] = {
                "name": item["name"],
                "qualname": item["qualname"],
                "path": item["path"],
                "line": item["line"],
                "depth": item["depth"],
                "target": item["target_name"],
            }
    return sorted(records.values(), key=lambda item: (item["path"], item["line"]))


def analyze(
    project: str | Path,
    symbol_query: str,
    *,
    depth: int = 1,
    scope: str = "all",
) -> dict[str, Any]:
    """Build a static impact report for a Python or Rust symbol."""
    if depth < 0:
        raise ValueError("depth must be zero or greater")
    if scope not in {"all", "production", "tests"}:
        raise ValueError("scope must be all, production, or tests")

    source_root = Path(project).expanduser().resolve()
    data = index_project(source_root)
    root, selected_route = _find_symbol(data, symbol_query)
    by_id = {symbol["id"]: symbol for symbol in data["symbols"]}

    call_incoming: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    inheritance_incoming: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(
        list
    )
    call_outgoing: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    for reference in data["references"]:
        source_id = reference.get("from")
        target_id = reference.get("to")
        if (
            not reference.get("resolved")
            or source_id not in by_id
            or target_id not in by_id
        ):
            continue
        if reference.get("kind") == "call":
            call_incoming[target_id].append((source_id, reference))
            call_outgoing[source_id].append((target_id, reference))
        elif reference.get("kind") == "inheritance":
            inheritance_incoming[target_id].append((source_id, reference))

    starts = {root["id"]}
    if root["kind"] == "class":
        starts.update(
            symbol["id"]
            for symbol in data["symbols"]
            if symbol["module"] == root["module"]
            and symbol["qualname"].startswith(root["qualname"] + ".")
        )
    callers_all = _walk(starts, call_incoming, by_id, depth)
    subclasses_all = _walk({root["id"]}, inheritance_incoming, by_id, depth)
    callees_all = _walk(starts, call_outgoing, by_id, depth)
    callers = [item for item in callers_all if _scope_matches(scope, item["path"])]
    importers = _importers(data, root, by_id, starts, depth, scope)
    subclasses = [
        item for item in subclasses_all if _scope_matches(scope, item["path"])
    ]

    incoming_ids = starts | {item["id"] for item in callers_all}
    caller_depth = {item["id"]: item["depth"] for item in callers_all}
    caller_depth.update({symbol_id: 0 for symbol_id in starts})
    routes = []
    for route in data["routes"]:
        if route["handler"] not in incoming_ids:
            continue
        if scope == "tests" and not _is_test_path(route["source_path"]):
            continue
        handler = by_id.get(route["handler"])
        routes.append(
            {
                "id": route["id"],
                "name": f"{', '.join(route['methods'])} {route['path'] or route['path_expression'] or '<dynamic>'}",
                "path": route["source_path"],
                "line": route["lineno"],
                "depth": caller_depth[route["handler"]],
                "handler": route["handler_name"],
                "handler_id": route["handler"],
                "framework": route["framework"],
                "resolved": route["resolved"],
                "route_path": route["path"] or route["path_expression"] or "<dynamic>",
                "methods": route["methods"],
                "handler_path": handler["path"] if handler else None,
            }
        )
    if selected_route:
        routes.insert(
            0,
            {
                "id": selected_route["id"],
                "name": f"{', '.join(selected_route['methods'])} {selected_route['path'] or selected_route['path_expression'] or '<dynamic>'}",
                "path": selected_route["source_path"],
                "line": selected_route["lineno"],
                "depth": 0,
                "handler": selected_route["handler_name"],
                "handler_id": selected_route["handler"],
                "framework": selected_route["framework"],
                "resolved": selected_route["resolved"],
                "route_path": selected_route["path"]
                or selected_route["path_expression"]
                or "<dynamic>",
            },
        )

    related_ids = (
        starts
        | {item["id"] for item in callers_all}
        | {item["id"] for item in subclasses_all}
    )
    tests = _related_tests(data, related_ids, importers, by_id, caller_depth)
    symbol_record = _node(root, 0, "static")
    symbol_record["selected_route"] = selected_route
    file_locations: dict[tuple[str, int, str], dict[str, Any]] = {}

    def add_location(path: str, line: int, role: str, name: str) -> None:
        file_locations[path, line, role] = {
            "path": path,
            "line": line,
            "role": role,
            "name": name,
        }

    add_location(root["path"], root["lineno"], "selected symbol", root["qualname"])
    for role, items in (
        ("caller", callers),
        (
            "dependency",
            [item for item in callees_all if _scope_matches(scope, item["path"])],
        ),
        ("importer", importers),
        ("subclass", subclasses),
        ("route", routes),
        ("test", tests),
    ):
        for item in items:
            add_location(
                item["path"], item["line"], role, item.get("qualname", item["name"])
            )

    return {
        "project": data["root"],
        "root_path": str(source_root),
        "git_revision": data.get("git_revision"),
        "symbol": symbol_record,
        "depth": depth,
        "scope": scope,
        "callers": callers,
        "importers": importers,
        "subclasses": subclasses,
        "callees": [
            item for item in callees_all if _scope_matches(scope, item["path"])
        ],
        "affected_routes": routes,
        "related_tests": tests,
        "affected_files": sorted(
            file_locations.values(),
            key=lambda item: (item["path"], item["line"], item["role"]),
        ),
    }


def render_terminal(report: dict[str, Any]) -> str:
    symbol = report["symbol"]
    lines = [
        f"Impact: {symbol['qualname']} ({symbol['path']}:{symbol['line']})",
        f"Depth: {report['depth']}  Scope: {report['scope']}",
    ]
    for key, title in (
        ("callers", "Callers"),
        ("callees", "Dependencies"),
        ("importers", "Importers"),
        ("subclasses", "Subclasses / implementors"),
        ("affected_routes", "Routes"),
        ("related_tests", "Related tests"),
        ("affected_files", "Affected files"),
    ):
        lines.append(f"\n{title}")
        if report[key]:
            lines.extend(
                f"  {item.get('qualname', item.get('name', item.get('route_path', item.get('role'))))} — {item['path']}:{item['line']}"
                + (f" (depth {item['depth']})" if "depth" in item else "")
                for item in report[key]
            )
        else:
            lines.append("  None found")
    return "\n".join(lines) + "\n"


def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, ensure_ascii=False) + "\n"


def _file_link(report: dict[str, Any], path: str, line: int) -> str:
    source = Path(report["root_path"], path).resolve().as_uri()
    return f"{html.escape(source)}#L{line}"


def render_html(report: dict[str, Any]) -> str:
    symbol = report["symbol"]
    sections = (
        ("callers", "Callers"),
        ("callees", "Dependencies"),
        ("importers", "Importers"),
        ("subclasses", "Subclasses / implementors"),
        ("affected_routes", "Routes"),
        ("related_tests", "Related tests"),
        ("affected_files", "Affected files"),
    )
    content = [
        "<!doctype html>",
        '<html lang="en"><meta charset="utf-8">',
        f"<title>Impact: {html.escape(symbol['qualname'])}</title>",
        "<style>body{font:15px/1.5 system-ui,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;color:#17202a}h1{font-size:1.7rem}h2{font-size:1.15rem;margin:1.6rem 0 .4rem}ul{padding-left:1.4rem}li{margin:.25rem 0}.meta{color:#52616b}a{color:#075985}</style>",
        "<body>",
        f'<h1>Impact: <a href="{_file_link(report, symbol["path"], symbol["line"])}">{html.escape(symbol["qualname"])}</a></h1>',
        f'<p class="meta">{html.escape(symbol["path"])}:{symbol["line"]} · depth {report["depth"]} · scope {html.escape(report["scope"])}</p>',
    ]
    for key, title in sections:
        content.append(f"<section><h2>{html.escape(title)}</h2>")
        items = report[key]
        if not items:
            content.append("<p>None found.</p></section>")
            continue
        content.append("<ul>")
        for item in items:
            label = item.get(
                "qualname",
                item.get("name", item.get("route_path", item.get("role", "reference"))),
            )
            depth_label = f" · depth {item['depth']}" if "depth" in item else ""
            content.append(
                f'<li><a href="{_file_link(report, item["path"], item["line"])}">'
                f"{html.escape(str(label))}</a> — {html.escape(item['path'])}:{item['line']}"
                f"{depth_label}</li>"
            )
        content.append("</ul></section>")
    content.append("</body></html>")
    return "\n".join(content) + "\n"


__all__ = ["analyze", "render_html", "render_json", "render_terminal"]
