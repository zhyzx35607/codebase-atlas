"""Dependency impact reports built from a Codebase Atlas index."""

from __future__ import annotations

import json
from collections import defaultdict, deque
from pathlib import Path, PurePosixPath
from typing import Any

from codebase_atlas.indexer import index_project


def _module_for_path(data: dict[str, Any], path: str) -> dict[str, Any] | None:
    return next((module for module in data["modules"] if module["path"] == path), None)


def _package(item: dict[str, Any]) -> str:
    module = item.get("module", "")
    return str(item.get("package") or module.split(".", 1)[0])


def _is_test_path(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return (
        any(part.lower() in {"test", "tests", "testing"} for part in parts[:-1])
        or Path(path).name.lower().startswith("test")
        or Path(path).name.lower().endswith("_test.py")
    )


def _symbol_matches(symbol: dict[str, Any], query: str) -> bool:
    names = {
        symbol["id"],
        symbol["name"],
        symbol["qualname"],
        f"{symbol['module']}.{symbol['qualname']}",
    }
    return query in names or query.casefold() in {name.casefold() for name in names}


def _find_root(
    data: dict[str, Any], query: str
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    symbols = [symbol for symbol in data["symbols"] if _symbol_matches(symbol, query)]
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
    if len(symbols) == 1:
        return symbols[0], None
    if len(symbols) > 1:
        choices = ", ".join(
            f"{item['qualname']} ({item['path']}:{item['lineno']})"
            for item in symbols[:8]
        )
        raise ValueError(
            f"symbol {query!r} is ambiguous; choose a qualified name: {choices}"
        )
    if routes:
        route = routes[0]
        handler = next(
            (symbol for symbol in data["symbols"] if symbol["id"] == route["handler"]),
            None,
        )
        if handler:
            return handler, route
    raise ValueError(f"symbol {query!r} was not found in {data['root']}")


def _node(
    symbol: dict[str, Any], depth: int = 0, confidence: str = "static"
) -> dict[str, Any]:
    return {
        "id": symbol["id"],
        "name": symbol["name"],
        "qualname": symbol["qualname"],
        "kind": symbol["kind"],
        "module": symbol["module"],
        "package": _package(symbol),
        "path": symbol["path"],
        "line": symbol["lineno"],
        "depth": depth,
        "confidence": confidence,
    }


def _matches_filters(
    node: dict[str, Any],
    package: str | None,
    file_type: str | None,
    kind: str | None,
    changed: str | None,
) -> bool:
    if package and not (
        node["module"] == package or node["module"].startswith(package + ".")
    ):
        return False
    if file_type:
        expected = file_type.lower().lstrip(".")
        if PurePosixPath(node["path"]).suffix.lower().lstrip(".") != expected:
            return False
    if kind and node["kind"].lower() != kind.lower():
        return False
    if changed:
        is_changed = node.get("change_status") is not None
        if (changed == "changed") != is_changed:
            return False
    return True


def analyze(
    project: str | Path,
    symbol_query: str,
    *,
    depth: int = 1,
    direction: str = "both",
    package: str | None = None,
    file_type: str | None = None,
    kind: str | None = None,
    changed: str | None = None,
) -> dict[str, Any]:
    """Resolve one indexed symbol and traverse its statically resolved call graph."""
    if depth < 0:
        raise ValueError("depth must be zero or greater")
    if direction not in {"incoming", "outgoing", "both"}:
        raise ValueError("direction must be incoming, outgoing, or both")
    if changed not in {None, "changed", "unchanged"}:
        raise ValueError("changed must be changed or unchanged")

    data = index_project(project)
    root, selected_route = _find_root(data, symbol_query)
    by_id = {symbol["id"]: symbol for symbol in data["symbols"]}
    changed_by_path = {
        item["path"]: item["status"] for item in data.get("changed_files", [])
    }

    def enriched(
        symbol: dict[str, Any], distance: int = 0, confidence: str = "static"
    ) -> dict[str, Any]:
        record = _node(symbol, distance, confidence)
        record["change_status"] = changed_by_path.get(symbol["path"])
        return record

    root_record = enriched(root)
    root_record["selected_route"] = selected_route
    if not _matches_filters(root_record, package, file_type, kind, changed):
        # A selected symbol stays visible even when the filters target its neighbors.
        root_record["filter_match"] = False
    else:
        root_record["filter_match"] = True

    # A class selection includes its methods as the class's implementation surface.
    starts = {root["id"]}
    if root["kind"] == "class":
        starts.update(
            symbol["id"]
            for symbol in data["symbols"]
            if symbol["module"] == root["module"]
            and symbol["qualname"].startswith(root["qualname"] + ".")
        )

    outgoing: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    incoming: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    for reference in data["references"]:
        source = reference.get("from")
        target = reference.get("to")
        if not reference.get("resolved") or not target or target not in by_id:
            continue
        if source and source in by_id:
            outgoing[source].append((target, reference))
            incoming[target].append((source, reference))

    def walk(
        starts_at: set[str], graph: dict[str, list[tuple[str, dict[str, Any]]]]
    ) -> list[dict[str, Any]]:
        found: dict[str, dict[str, Any]] = {}
        visited = set(starts_at)
        queue = deque((symbol_id, 0) for symbol_id in sorted(starts_at))
        while queue:
            current, distance = queue.popleft()
            if distance >= depth:
                continue
            for neighbor, reference in graph.get(current, []):
                if neighbor in visited:
                    continue
                visited.add(neighbor)
                next_distance = distance + 1
                item = enriched(
                    by_id[neighbor],
                    next_distance,
                    reference.get("confidence", "static"),
                )
                if _matches_filters(item, package, file_type, kind, changed):
                    found[neighbor] = item
                queue.append((neighbor, next_distance))
        return sorted(
            found.values(),
            key=lambda item: (
                item["depth"],
                item["path"],
                item["line"],
                item["qualname"],
            ),
        )

    callers = walk(starts, incoming) if direction in {"incoming", "both"} else []
    callees = walk(starts, outgoing) if direction in {"outgoing", "both"} else []
    incoming_ids = starts | {item["id"] for item in callers}
    related_ids = (
        starts | {item["id"] for item in callers} | {item["id"] for item in callees}
    )

    routes = []
    for route in data["routes"]:
        handler_id = route["handler"]
        if handler_id not in incoming_ids:
            continue
        handler = by_id.get(handler_id)
        route_package = handler["module"] if handler else route["module"]
        if package and not (
            route_package == package or route_package.startswith(package + ".")
        ):
            continue
        if file_type and PurePosixPath(route["source_path"]).suffix.lower().lstrip(
            "."
        ) != file_type.lower().lstrip("."):
            continue
        if kind and kind.lower() not in {
            "route",
            (handler or {}).get("kind", "").lower(),
        }:
            continue
        status = changed_by_path.get(route["source_path"])
        if changed and ((changed == "changed") != (status is not None)):
            continue
        routes.append(
            {
                "id": route["id"],
                "methods": route["methods"],
                "path": route["path"] or route["path_expression"] or "<dynamic>",
                "resolved": route["resolved"],
                "handler": route["handler_name"],
                "handler_id": handler_id,
                "module": route["module"],
                "package": route_package.split(".", 1)[0],
                "path_source": route["source_path"],
                "line": route["lineno"],
                "framework": route["framework"],
                "change_status": status,
            }
        )

    test_paths = {
        module["path"] for module in data["modules"] if _is_test_path(module["path"])
    }
    related_tests = set()
    for module in data["modules"]:
        if module["path"] not in test_paths:
            continue
        if any(
            reference.get("to") in related_ids for reference in module["references"]
        ):
            related_tests.add(module["path"])
    if package:
        related_tests = {
            path
            for path in related_tests
            if (module := _module_for_path(data, path))
            and (module["name"] == package or module["name"].startswith(package + "."))
        }
    if file_type:
        related_tests = {
            path
            for path in related_tests
            if PurePosixPath(path).suffix.lower().lstrip(".")
            == file_type.lower().lstrip(".")
        }
    if changed:
        related_tests = {
            path
            for path in related_tests
            if (path in changed_by_path) == (changed == "changed")
        }

    affected_files = {
        root_record["path"],
        *(item["path"] for item in callers),
        *(item["path"] for item in callees),
        *(item["path_source"] for item in routes),
        *related_tests,
    }
    files = [
        {
            "path": path,
            "change_status": changed_by_path.get(path),
            "changed": path in changed_by_path,
        }
        for path in sorted(affected_files)
    ]

    return {
        "project": data["root"],
        "git_revision": data.get("git_revision"),
        "symbol": root_record,
        "direction": direction,
        "depth": depth,
        "filters": {
            "package": package,
            "file_type": file_type,
            "kind": kind,
            "changed": changed,
        },
        "callers": callers,
        "callees": callees,
        "affected_routes": routes,
        "related_tests": sorted(related_tests),
        "affected_files": files,
    }


def _symbol_link(item: dict[str, Any]) -> str:
    return f"[{item['qualname']}](<{item['path']}#L{item['line']}>)"


def render_markdown(report: dict[str, Any]) -> str:
    symbol = report["symbol"]
    lines = [
        f"# Impact: {symbol['qualname']}",
        "",
        f"Project: `{report['project']}`  ",
        f"Location: [`{symbol['path']}:{symbol['line']}`](<{symbol['path']}#L{symbol['line']}>)  ",
        f"Git revision: `{report['git_revision'] or 'not in a Git repository'}`  ",
        f"Traversal: `{report['direction']}`, depth `{report['depth']}`",
    ]
    for key, title in (("callers", "Callers"), ("callees", "Callees")):
        lines.extend(["", f"## {title}"])
        if report[key]:
            for item in report[key]:
                lines.append(
                    f"- {_symbol_link(item)} — `{item['kind']}`, depth {item['depth']}, {item['confidence']}"
                )
        else:
            lines.append("- None found within the selected traversal and filters.")
    lines.extend(["", "## Affected routes"])
    if report["affected_routes"]:
        for route in report["affected_routes"]:
            methods = ", ".join(route["methods"])
            lines.append(
                f"- [{methods} {route['path']}](<{route['path_source']}#L{route['line']}>) — `{route['handler']}` in `{route['path_source']}:{route['line']}`"
            )
    else:
        lines.append("- None found through the selected callers.")
    lines.extend(["", "## Related tests"])
    if report["related_tests"]:
        lines.extend(f"- [`{path}`](<{path}>)" for path in report["related_tests"])
    else:
        lines.append("- None found in indexed test files.")
    lines.extend(["", "## Affected files"])
    if report["affected_files"]:
        for item in report["affected_files"]:
            state = f" — changed ({item['change_status']})" if item["changed"] else ""
            lines.append(f"- [`{item['path']}`](<{item['path']}>)" + state)
    else:
        lines.append("- None")
    lines.append("")
    return "\n".join(lines)


def render_text(report: dict[str, Any]) -> str:
    symbol = report["symbol"]
    lines = [
        f"Impact: {symbol['qualname']} ({symbol['path']}:{symbol['line']})",
        f"Git revision: {report['git_revision'] or 'unknown'}",
    ]
    for key, title in (("callers", "Callers"), ("callees", "Callees")):
        lines.append(f"\n{title}:")
        lines.extend(
            f"  {item['qualname']} — {item['path']}:{item['line']} (depth {item['depth']})"
            for item in report[key]
        )
        if not report[key]:
            lines.append("  None found")
    lines.append("\nAffected routes:")
    lines.extend(
        f"  {', '.join(route['methods'])} {route['path']} — {route['path_source']}:{route['line']}"
        for route in report["affected_routes"]
    )
    lines.append("\nRelated tests:")
    lines.extend(f"  {path}" for path in report["related_tests"])
    lines.append("")
    return "\n".join(lines)


def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, ensure_ascii=False) + "\n"
