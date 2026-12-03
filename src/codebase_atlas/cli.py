from __future__ import annotations

import argparse
import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__
from .indexer import scan
from .review_risk import analyze
from .review_risk.render import render_checklist, render_html, render_terminal


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="codebase-atlas", description="Browse a local Python codebase without uploading it.")
    parser.add_argument("--version", action="version", version=f"codebase-atlas {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    scan_command = commands.add_parser("scan", help="index a Python project into a local Atlas directory")
    scan_command.add_argument("project", type=Path, help="project directory to index")
    scan_command.add_argument("--out", type=Path, default=Path(".atlas"), help="output directory (default: .atlas)")

    review_command = commands.add_parser("review", help="rank changed symbols by downstream review risk")
    review_command.add_argument("--repo", type=Path, required=True, help="git repository to compare")
    review_command.add_argument("--base", required=True, help="base git revision")
    review_command.add_argument("--head", required=True, help="head git revision")
    review_command.add_argument("--html", type=Path, help="write a clickable HTML risk report")
    review_command.add_argument("--markdown", type=Path, help="write a Markdown reviewer checklist")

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
        if args.command == "review":
            report = analyze(args.repo, args.base, args.head)
            print(render_terminal(report), end="")
            for path, render in ((args.html, render_html), (args.markdown, render_checklist)):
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
