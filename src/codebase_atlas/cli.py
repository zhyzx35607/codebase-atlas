from __future__ import annotations

import argparse
import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import __version__
from .architecture import build_graph
from .architecture.render import render_html as render_diagram_html
from .architecture.render import render_mermaid, render_svg
from .history import GitHistory
from .indexer import index_project, scan
from .review_risk import analyze
from .review_risk.render import render_checklist, render_html, render_terminal


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codebase-atlas",
        description="Browse a local Python codebase without uploading it.",
    )
    parser.add_argument(
        "--version", action="version", version=f"codebase-atlas {__version__}"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    scan_command = commands.add_parser(
        "scan", help="index a Python project into a local Atlas directory"
    )
    scan_command.add_argument("project", type=Path, help="project directory to index")
    scan_command.add_argument(
        "--out",
        type=Path,
        default=Path(".atlas"),
        help="output directory (default: .atlas)",
    )

    diagram_command = commands.add_parser(
        "diagram", help="export a module dependency diagram from an existing index"
    )
    diagram_command.add_argument(
        "atlas",
        type=Path,
        help="Atlas directory or index.json produced by `atlas scan`",
    )
    diagram_command.add_argument(
        "--format",
        choices=("mermaid", "svg", "html"),
        help="output format (default: infer from --out, otherwise html)",
    )
    diagram_command.add_argument(
        "--out",
        type=Path,
        help="output file (default: architecture.html/.svg/.mmd in the Atlas directory)",
    )
    diagram_command.add_argument(
        "--package",
        action="append",
        help="include this package and descendants; repeat to include multiple packages",
    )

    routes_command = commands.add_parser(
        "routes", help="list statically discoverable HTTP routes"
    )
    routes_command.add_argument(
        "project", type=Path, help="project directory to inspect"
    )
    routes_command.add_argument(
        "--json", action="store_true", help="print routes as JSON"
    )

    review_command = commands.add_parser(
        "review", help="rank changed symbols by downstream review risk"
    )
    review_command.add_argument(
        "--repo", type=Path, required=True, help="git repository to compare"
    )
    review_command.add_argument("--base", required=True, help="base git revision")
    review_command.add_argument("--head", required=True, help="head git revision")
    review_command.add_argument(
        "--html", type=Path, help="write a clickable HTML risk report"
    )
    review_command.add_argument(
        "--markdown", type=Path, help="write a Markdown reviewer checklist"
    )

    history_command = commands.add_parser(
        "history", help="inspect Git commits, diffs, and line ownership"
    )
    history_views = history_command.add_subparsers(dest="history_view", required=True)

    def add_history_options(command: argparse.ArgumentParser) -> None:
        command.add_argument(
            "--repo",
            type=Path,
            default=Path("."),
            help="Git working directory (default: .)",
        )
        command.add_argument(
            "--json", action="store_true", help="print machine-readable JSON"
        )

    file_history = history_views.add_parser(
        "file", help="show recent commits affecting a file"
    )
    file_history.add_argument("path", help="repository-relative file path")
    file_history.add_argument(
        "--limit", type=int, default=20, help="maximum commits to show (default: 20)"
    )
    add_history_options(file_history)

    symbol_history = history_views.add_parser(
        "symbol", help="show commits affecting a symbol's lines"
    )
    symbol_history.add_argument(
        "symbol", help="symbol name, qualified name, or index ID"
    )
    symbol_history.add_argument(
        "--atlas", type=Path, help="scan output directory or index.json"
    )
    symbol_history.add_argument(
        "--limit", type=int, default=20, help="maximum commits to show (default: 20)"
    )
    add_history_options(symbol_history)

    commit_history = history_views.add_parser(
        "commit", help="show a commit's changed files and diffs"
    )
    commit_history.add_argument("revision", help="commit hash or Git revision")
    add_history_options(commit_history)

    blame_history = history_views.add_parser(
        "blame", help="show line ownership for a file"
    )
    blame_history.add_argument("path", help="repository-relative file path")
    blame_history.add_argument(
        "--line", type=int, required=True, help="first line to blame"
    )
    blame_history.add_argument(
        "--end-line", type=int, help="last line to blame, inclusive"
    )
    add_history_options(blame_history)

    serve_command = commands.add_parser(
        "serve", help="serve a generated Atlas directory in your browser"
    )
    serve_command.add_argument(
        "atlas", type=Path, help="directory produced by `codebase-atlas scan`"
    )
    serve_command.add_argument(
        "--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)"
    )
    serve_command.add_argument(
        "--port", type=int, default=8000, help="port (default: 8000)"
    )
    return parser


class _AtlasRequestHandler(SimpleHTTPRequestHandler):
    def __init__(
        self, *args: object, directory: str, project_root: Path | None, **kwargs: object
    ) -> None:
        self.project_root = project_root
        super().__init__(*args, directory=directory, **kwargs)

    def _json(self, result: dict[str, object]) -> None:
        payload = json.dumps(result, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        if parsed.path not in {"/api/history", "/api/commit"}:
            super().do_GET()
            return
        if self.project_root is None:
            self._json(
                {
                    "available": False,
                    "reason": "This Atlas index is not connected to a source directory. Re-run `atlas scan`.",
                }
            )
            return

        query = parse_qs(parsed.query)
        history = GitHistory(self.project_root)
        if parsed.path == "/api/commit":
            revision = query.get("hash", [""])[0]
            self._json(
                history.commit(revision)
                if revision
                else {"available": False, "reason": "A commit hash is required."}
            )
            return

        path = query.get("path", [""])[0]
        if not path:
            self._json(
                {
                    "available": False,
                    "reason": "A repository-relative file path is required.",
                    "commits": [],
                    "blame": [],
                }
            )
            return
        try:
            start_value = query.get("start", [None])[0]
            end_value = query.get("end", [None])[0]
            start = int(start_value) if start_value else None
            end = int(end_value) if end_value else None
            limit = int(query.get("limit", ["20"])[0])
        except ValueError:
            self._json(
                {
                    "available": False,
                    "reason": "Line numbers and limit must be integers.",
                    "commits": [],
                    "blame": [],
                }
            )
            return

        result = history.file_history(path, start=start, end=end, limit=limit)
        result["blame"] = []
        if result.get("available"):
            if start is None:
                source = self.project_root / path
                try:
                    line_count = len(source.read_bytes().splitlines())
                except OSError:
                    line_count = 0
                blame_start, blame_end = (1, min(line_count, 200))
            else:
                blame_start = max(1, start)
                blame_end = max(blame_start, end if end is not None else blame_start)
            if blame_end >= blame_start:
                blame = history.blame(
                    path, blame_start, min(blame_end, blame_start + 199)
                )
                result["blame"] = blame.get("blame", [])
                if not blame.get("available"):
                    result["blame_reason"] = blame.get("reason")
        self._json(result)


def _serve(atlas: Path, host: str, port: int) -> None:
    directory = atlas.expanduser().resolve()
    if not directory.is_dir():
        raise ValueError(f"Atlas directory does not exist: {directory}")
    project_root = None
    try:
        index = json.loads((directory / "index.json").read_text(encoding="utf-8"))
        source_root = index.get("source_root")
        if isinstance(source_root, str):
            project_root = (directory / source_root).resolve()
    except (OSError, json.JSONDecodeError):
        pass
    handler = partial(
        _AtlasRequestHandler, directory=str(directory), project_root=project_root
    )
    server = ThreadingHTTPServer((host, port), handler)
    print(f"Serving {directory} at http://{host}:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nAtlas server stopped.")
    finally:
        server.server_close()


def _print_routes(routes: list[dict[str, object]]) -> None:
    if not routes:
        print("No statically discoverable FastAPI or Flask routes found.")
        return
    for route in routes:
        methods = ", ".join(str(method) for method in route["methods"])
        path = (
            route["path"]
            if route["resolved"]
            else f"UNRESOLVED ({route['path_expression'] or 'dynamic path expression'})"
        )
        print(f"{methods:<16} {path}")
        print(
            f"  {route['handler_name']}  {route['source_path']}:{route['lineno']}  [{route['framework']}]"
        )
        if route["prefixes"]:
            print(
                f"  prefix chain {' + '.join(str(prefix) for prefix in route['prefixes'])}"
            )


def _endpoint_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m atlas.endpoint_explorer",
        description="Find statically declared FastAPI endpoints and inspect their handlers.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    list_command = commands.add_parser("list", help="list indexed FastAPI endpoints")
    list_command.add_argument(
        "project", type=Path, help="Python project directory to index"
    )
    list_command.add_argument("--method", help="filter by HTTP method")
    list_command.add_argument("--path", help="filter by resolved endpoint path")
    list_command.add_argument("--format", choices=("text", "json"), default="text")

    show_command = commands.add_parser(
        "show", help="show an endpoint handler and its indexed calls"
    )
    show_command.add_argument(
        "project", type=Path, help="Python project directory to index"
    )
    show_command.add_argument(
        "--method", required=True, help="HTTP method, such as GET"
    )
    show_command.add_argument("--path", required=True, help="resolved endpoint path")
    show_command.add_argument("--format", choices=("text", "json"), default="text")
    return parser


def _print_endpoints(routes: list[dict[str, object]]) -> None:
    if not routes:
        print("No statically discoverable FastAPI endpoints found.")
        return
    _print_routes(routes)


def _endpoint_matches(
    route: dict[str, object], method: str | None, path: str | None
) -> bool:
    if route["framework"] != "fastapi":
        return False
    if method and method.upper() not in route["methods"]:
        return False
    return not (path and (not route["resolved"] or route["path"] != path))


def _endpoint_details(
    data: dict[str, object], route: dict[str, object]
) -> dict[str, object]:
    symbols = {symbol["id"]: symbol for symbol in data["symbols"]}
    handler = symbols.get(route["handler"])
    callees = []
    for reference in data["references"]:
        if reference["from"] != route["handler"]:
            continue
        callee = symbols.get(reference.get("to")) if reference.get("resolved") else None
        callees.append(
            {
                "name": callee["qualname"] if callee else reference["target"],
                "symbol": callee,
                "path": reference["path"],
                "line": reference["line"],
                "source": reference["source"],
                "status": reference["confidence"] if callee else "unresolved",
            }
        )
    return {"route": route, "handler": handler, "callees": callees}


def _print_endpoint_details(details: list[dict[str, object]]) -> None:
    if not details:
        print("No FastAPI endpoint matches that method and path.")
        return
    for detail in details:
        route = detail["route"]
        handler = detail["handler"]
        methods = ", ".join(route["methods"])
        path = (
            route["path"]
            if route["resolved"]
            else f"UNRESOLVED ({route['path_expression'] or 'dynamic path expression'})"
        )
        print(f"{methods} {path}")
        if handler:
            print(
                f"Handler {handler['qualname']}  {handler['path']}:{handler['lineno']}"
            )
        else:
            print(
                f"Handler {route['handler_name']}  {route['source_path']}:{route['lineno']} (symbol unavailable)"
            )
        callees = detail["callees"]
        if not callees:
            print("  No calls indexed in the handler.")
        for callee in callees:
            status = str(callee["status"]).upper()
            symbol = callee["symbol"]
            location = (
                f"{symbol['path']}:{symbol['lineno']}"
                if symbol
                else "location unavailable"
            )
            print(
                f"  {status} {callee['name']}  {location}  (called at {callee['path']}:{callee['line']})"
            )


def endpoint_main(argv: list[str] | None = None) -> int:
    """Entry point for `python -m atlas.endpoint_explorer`."""
    parser = _endpoint_parser()
    args = parser.parse_args(argv)
    try:
        data = index_project(args.project)
        routes = [
            route
            for route in data["routes"]
            if _endpoint_matches(route, args.method, args.path)
        ]
        if args.command == "list":
            if args.format == "json":
                print(json.dumps(routes, indent=2))
            else:
                _print_endpoints(routes)
            return 0

        details = [_endpoint_details(data, route) for route in routes]
        if args.format == "json":
            print(json.dumps(details[0] if len(details) == 1 else details, indent=2))
        else:
            _print_endpoint_details(details)
        return 0 if details else 1
    except (OSError, ValueError) as error:
        parser.error(str(error))


def _symbol_index(project: Path, atlas: Path | None) -> list[dict[str, object]]:
    if atlas is None:
        return index_project(project)["symbols"]
    index_path = atlas / "index.json" if atlas.is_dir() else atlas
    index = json.loads(index_path.expanduser().read_text(encoding="utf-8"))
    symbols = index.get("symbols", [])
    if not isinstance(symbols, list):
        raise TypeError(f"No symbols found in Atlas index: {index_path}")
    return symbols


def _history_result(args: argparse.Namespace) -> dict[str, object]:
    history = GitHistory(args.repo)
    if args.history_view == "file":
        return history.file_history(args.path, limit=args.limit)
    if args.history_view == "blame":
        return history.blame(args.path, args.line, args.end_line)
    if args.history_view == "commit":
        return history.commit(args.revision)

    symbols = _symbol_index(args.repo, args.atlas)
    matches = [
        symbol
        for symbol in symbols
        if args.symbol
        in {
            symbol.get("id"),
            symbol.get("name"),
            symbol.get("qualname"),
            f"{symbol.get('module')}:{symbol.get('qualname')}",
        }
    ]
    if not matches:
        return {
            "available": False,
            "reason": f"No indexed symbol matches '{args.symbol}'.",
            "commits": [],
        }
    if len(matches) > 1:
        locations = ", ".join(
            f"{symbol.get('path')}:{symbol.get('lineno')}" for symbol in matches[:8]
        )
        return {
            "available": False,
            "reason": f"Symbol '{args.symbol}' is ambiguous. Matches: {locations}",
            "commits": [],
        }
    symbol = matches[0]
    path = str(symbol.get("path", ""))
    start = int(symbol.get("start_lineno", symbol.get("lineno", 1)))
    end = int(symbol.get("end_lineno", start))
    result = history.file_history(path, start=start, end=end, limit=args.limit)
    result["symbol"] = symbol
    result["start"] = start
    result["end"] = end
    return result


def _print_history(result: dict[str, object], view: str) -> None:
    if not result.get("available"):
        print(
            f"History unavailable: {result.get('reason', 'Git history could not be read.')}"
        )
        return
    if view in {"file", "symbol"}:
        symbol = result.get("symbol")
        path = (
            symbol.get("path") if isinstance(symbol, dict) else result.get("path", "")
        )
        print(f"History for {path}")
        commits = result.get("commits", [])
        if not commits:
            print("No commits found.")
        for commit in commits:
            if not isinstance(commit, dict):
                continue
            print(
                f"{commit.get('short_hash', '')}  {commit.get('date', '')}  {commit.get('author', '')}  {commit.get('subject', '')}"
            )
            for path in commit.get("files", []):
                print(f"  {path}")
    elif view == "blame":
        print(f"Blame for {result.get('path', '')}")
        for item in result.get("blame", []):
            print(
                f"{item.get('line')} {item.get('author')} {item.get('short_hash')} {item.get('date')} | {item.get('text')}"
            )
    else:
        commit = result.get("commit", {})
        print(
            f"{commit.get('hash', '')}  {commit.get('date', '')}  {commit.get('author', '')}"
        )
        print(str(commit.get("subject", "")))
        for item in commit.get("files", []):
            print(
                f"\n{item.get('status', '')} {item.get('path', '')} (+{item.get('additions', 0)} -{item.get('deletions', 0)})"
            )
            if item.get("patch"):
                print(
                    item["patch"], end="" if str(item["patch"]).endswith("\n") else "\n"
                )


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "scan":
            data = scan(args.project, args.out)
            print(
                f"Indexed {len(data['modules'])} modules and {len(data['symbols'])} symbols into {args.out}"
            )
            return 0
        if args.command == "diagram":
            atlas = args.atlas.expanduser()
            index_path = atlas / "index.json" if atlas.is_dir() else atlas
            data = json.loads(index_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("modules"), list):
                raise ValueError("expected an Atlas index containing a modules list")
            graph = build_graph(data, args.package)
            suffixes = {
                ".mmd": "mermaid",
                ".mermaid": "mermaid",
                ".svg": "svg",
                ".html": "html",
                ".htm": "html",
            }
            format_name = (
                args.format
                or (suffixes.get(args.out.suffix.lower()) if args.out else None)
                or "html"
            )
            extension = {"mermaid": "mmd", "svg": "svg", "html": "html"}[format_name]
            output = (
                args.out.expanduser()
                if args.out
                else index_path.parent / f"architecture.{extension}"
            )
            render = {
                "mermaid": render_mermaid,
                "svg": render_svg,
                "html": render_diagram_html,
            }[format_name]
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(render(graph), encoding="utf-8")
            print(
                f"Wrote {output} ({len(graph['nodes'])} modules, {len(graph['edges'])} dependencies)"
            )
            return 0
        if args.command == "routes":
            routes = index_project(args.project)["routes"]
            if args.json:
                print(json.dumps(routes, indent=2))
            else:
                _print_routes(routes)
            return 0
        if args.command == "history":
            result = _history_result(args)
            if args.json:
                print(json.dumps(result, indent=2, ensure_ascii=False))
            else:
                _print_history(result, args.history_view)
            return 0
        if args.command == "review":
            report = analyze(args.repo, args.base, args.head)
            print(render_terminal(report), end="")
            for path, render in (
                (args.html, render_html),
                (args.markdown, render_checklist),
            ):
                if path is not None:
                    output = path.expanduser()
                    output.parent.mkdir(parents=True, exist_ok=True)
                    output.write_text(render(report), encoding="utf-8")
                    print(f"Wrote {output}")
            return 0
        if args.command == "serve":
            _serve(args.atlas, args.host, args.port)
            return 0
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return 2
