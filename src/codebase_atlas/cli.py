from __future__ import annotations

import argparse
import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__
from .indexer import index_project, scan


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="codebase-atlas", description="Browse a local Python codebase without uploading it.")
    parser.add_argument("--version", action="version", version=f"codebase-atlas {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    scan_command = commands.add_parser("scan", help="index a Python project into a local Atlas directory")
    scan_command.add_argument("project", type=Path, help="project directory to index")
    scan_command.add_argument("--out", type=Path, default=Path(".atlas"), help="output directory (default: .atlas)")

    routes_command = commands.add_parser("routes", help="list statically discoverable FastAPI and Flask routes")
    routes_command.add_argument("project", type=Path, nargs="?", default=Path("."), help="Python project directory (default: current directory)")
    routes_command.add_argument("--json", action="store_true", help="print route records as JSON")

    serve_command = commands.add_parser("serve", help="serve a generated Atlas directory in your browser")
    serve_command.add_argument("atlas", type=Path, help="directory produced by `codebase-atlas scan`")
    serve_command.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    serve_command.add_argument("--port", type=int, default=8000, help="port (default: 8000)")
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
        path = route["path"] if route["resolved"] else f"UNRESOLVED ({route['path_expression'] or 'dynamic path expression'})"
        print(f"{methods:<16} {path}")
        print(f"  {route['handler_name']}  {route['source_path']}:{route['lineno']}  [{route['framework']}]")
        if route["prefixes"]:
            print(f"  prefix chain {' + '.join(str(prefix) for prefix in route['prefixes'])}")


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "scan":
            data = scan(args.project, args.out)
            print(f"Indexed {len(data['modules'])} modules and {len(data['symbols'])} symbols into {args.out}")
            return 0
        if args.command == "routes":
            data = index_project(args.project)
            if args.json:
                print(json.dumps(data["routes"], indent=2))
            else:
                _print_routes(data["routes"])
            return 0
        if args.command == "serve":
            _serve(args.atlas, args.host, args.port)
            return 0
    except ValueError as error:
        parser.error(str(error))
    return 2
