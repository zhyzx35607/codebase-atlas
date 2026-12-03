from __future__ import annotations

import argparse
import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__
from .architecture import build_graph
from .architecture.render import render_html as render_diagram_html
from .architecture.render import render_mermaid, render_svg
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


def _serve(atlas: Path, host: str, port: int) -> None:
    directory = atlas.expanduser().resolve()
    if not directory.is_dir():
        raise ValueError(f"Atlas directory does not exist: {directory}")
    handler = partial(SimpleHTTPRequestHandler, directory=str(directory))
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
