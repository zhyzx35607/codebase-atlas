from __future__ import annotations

import argparse
import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from atlas.impact_explorer import analyze as analyze_impact
from atlas.impact_explorer import render_json, render_markdown, render_text

from . import __version__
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

    routes_command = commands.add_parser(
        "routes", help="list statically discovered HTTP routes"
    )
    routes_command.add_argument(
        "project", type=Path, help="project directory to inspect"
    )
    routes_command.add_argument(
        "--json", action="store_true", help="print JSON route records"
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

    impact_command = commands.add_parser(
        "impact", help="trace callers, callees, routes, and tests for a symbol"
    )
    impact_command.add_argument("project", type=Path, help="project directory to index")
    impact_command.add_argument(
        "--symbol", required=True, help="symbol name, qualified name, ID, or route path"
    )
    impact_command.add_argument(
        "--depth",
        type=int,
        default=1,
        help="maximum call-graph traversal depth (default: 1)",
    )
    impact_command.add_argument(
        "--direction",
        choices=("incoming", "outgoing", "both"),
        default="both",
        help="traverse callers, callees, or both",
    )
    impact_command.add_argument(
        "--package", help="limit related symbols to this package or module prefix"
    )
    impact_command.add_argument(
        "--file-type", help="limit results by file extension, such as py"
    )
    impact_command.add_argument(
        "--kind",
        help="limit related symbols by kind: class, function, config, or route",
    )
    impact_command.add_argument(
        "--changed",
        choices=("changed", "unchanged"),
        help="limit results by working-tree status against the indexed Git revision",
    )
    impact_command.add_argument(
        "--format",
        choices=("markdown", "json", "text"),
        default="markdown",
        help="report format (default: markdown)",
    )
    impact_format = impact_command.add_mutually_exclusive_group()
    impact_format.add_argument(
        "--json", dest="format", action="store_const", const="json", help="print JSON"
    )
    impact_format.add_argument(
        "--markdown",
        dest="format",
        action="store_const",
        const="markdown",
        help="print Markdown",
    )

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
        if args.command == "routes":
            routes = index_project(args.project)["routes"]
            if args.json:
                print(json.dumps(routes, indent=2))
            else:
                _print_routes(routes)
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
        if args.command == "impact":
            report = analyze_impact(
                args.project,
                args.symbol,
                depth=args.depth,
                direction=args.direction,
                package=args.package,
                file_type=args.file_type,
                kind=args.kind,
                changed=args.changed,
            )
            render = {
                "markdown": render_markdown,
                "json": render_json,
                "text": render_text,
            }[args.format]
            print(render(report), end="")
            return 0
        if args.command == "serve":
            _serve(args.atlas, args.host, args.port)
            return 0
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return 2
