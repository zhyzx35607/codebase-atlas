from __future__ import annotations

import argparse
import json
import os
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from atlas.duplicate_blocks import find_duplicates
from atlas.duplicate_blocks import render_html as render_duplicates_html
from atlas.env_guide import analyze as analyze_env_guide
from atlas.env_guide import render_terminal as render_env_guide_terminal
from atlas.env_guide import write_reports as write_env_guide_reports
from atlas.impact_explorer import analyze as analyze_impact
from atlas.impact_explorer import render_json, render_markdown, render_text
from atlas.impact_report import analyze as analyze_impact_report
from atlas.impact_report import render_html as render_impact_html
from atlas.impact_report import render_json as render_impact_json
from atlas.impact_report import render_terminal as render_impact_terminal
from atlas.route_map import scan_routes
from atlas.route_map.render import (
    render_html as render_route_map_html,
)
from atlas.route_map.render import (
    render_markdown as render_route_map_markdown,
)
from atlas.route_map.render import (
    render_text as render_route_map_text,
)
from atlas.symbol_calls import (
    analyze as analyze_symbol_calls,
)
from atlas.symbol_calls import (
    render_html as render_symbol_calls_html,
)
from atlas.symbol_calls import (
    render_json as render_symbol_calls_json,
)
from atlas.symbol_calls import (
    render_text as render_symbol_calls_text,
)

from . import __version__
from .api_catalog import build_api_catalog
from .api_catalog import render_html as render_api_catalog_html
from .api_catalog import render_terminal as render_api_catalog_terminal
from .architecture import build_graph, filter_graph
from .architecture.render import (
    render_html as render_diagram_html,
)
from .architecture.render import (
    render_mermaid,
    render_svg,
)
from .database_map_render import render_html as render_database_map_html
from .database_map_render import render_mermaid as render_database_map_mermaid
from .history import GitHistory
from .indexer import index_project, scan
from .review_risk import analyze
from .review_risk.render import (
    render_checklist,
    render_terminal,
)
from .review_risk.render import (
    render_html as render_review_html,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codebase-atlas",
        description="Browse a local codebase without uploading it.",
    )
    parser.add_argument(
        "--version", action="version", version=f"codebase-atlas {__version__}"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    scan_command = commands.add_parser(
        "scan", help="index a source project into a local Atlas directory"
    )
    scan_command.add_argument("project", type=Path, help="project directory to index")
    scan_command.add_argument(
        "--out",
        type=Path,
        default=Path(".atlas"),
        help="output directory (default: .atlas)",
    )

    history_command = commands.add_parser("history", help="查看符号、文件和提交历史")
    history_actions = history_command.add_subparsers(
        dest="history_action", required=True
    )
    for action, help_text, positional in (
        ("file", "查看文件提交记录", "path"),
        ("symbol", "查看符号提交记录", "query"),
        ("commit", "查看提交及其差异", "revision"),
        ("blame", "查看源码行归属", "path"),
    ):
        item = history_actions.add_parser(action, help=help_text)
        item.add_argument(positional, help=help_text)
        item.add_argument("--repo", type=Path, required=True, help="Git 仓库目录")
        item.add_argument("--json", action="store_true", help="输出 JSON")
        if action == "symbol":
            item.add_argument("--atlas", type=Path, help="可选的已生成 Atlas 索引目录")
        if action in {"file", "symbol"}:
            item.add_argument("--limit", type=int, default=20, help="提交记录数量")
        if action == "blame":
            item.add_argument("--line", type=int, required=True, help="起始行号")
            item.add_argument("--end", type=int, help="结束行号")

    routes_command = commands.add_parser(
        "routes", help="静态扫描 FastAPI 路由并生成离线接口地图"
    )
    routes_command.add_argument("project", type=Path, help="要扫描的 FastAPI 项目目录")
    routes_command.add_argument(
        "--format",
        choices=("table", "json", "markdown", "html"),
        default="table",
        help="输出格式：终端表格、JSON、Markdown 或 HTML（默认：table）",
    )
    routes_format = routes_command.add_mutually_exclusive_group()
    routes_format.add_argument(
        "--json",
        dest="format",
        action="store_const",
        const="json",
        help="输出接口与待确认项的 JSON",
    )
    routes_format.add_argument(
        "--markdown",
        dest="format",
        action="store_const",
        const="markdown",
        help="输出 Markdown 表格",
    )
    routes_command.add_argument(
        "--out",
        "--html",
        dest="out",
        type=Path,
        help="HTML 报告路径；默认写入项目目录下的 routes.html",
    )
    routes_command.add_argument("--search", help="按路径、处理函数、标签或分组搜索")
    routes_command.add_argument("--method", help="仅显示含此 HTTP 方法的路由")
    routes_command.add_argument("--group", help="按路由分组筛选")
    routes_command.set_defaults(format="table")

    env_guide_command = commands.add_parser(
        "env-guide", help="生成环境变量清单、HTML 指南和 .env.example"
    )
    env_guide_command.add_argument(
        "project", type=Path, help="要扫描的 Python 项目目录"
    )
    env_guide_command.add_argument(
        "--output",
        type=Path,
        default=Path(".atlas/env-guide"),
        help="报告输出目录（默认：.atlas/env-guide）",
    )

    catalog_command = commands.add_parser(
        "api-catalog", help="generate a FastAPI endpoint catalog and curl examples"
    )
    catalog_command.add_argument(
        "--root", type=Path, required=True, help="FastAPI project root"
    )
    catalog_command.add_argument(
        "--base-url", required=True, help="service URL, such as http://127.0.0.1:8000"
    )
    catalog_command.add_argument(
        "--html", type=Path, help="HTML report path (default: <root>/api-catalog.html)"
    )

    database_map_command = commands.add_parser(
        "database-map", help="map statically declared database models and relationships"
    )
    database_map_command.add_argument(
        "project", type=Path, help="project directory to inspect"
    )
    database_map_command.add_argument(
        "--format",
        choices=("json", "mermaid", "html"),
        default="json",
        help="output format (default: json)",
    )
    database_map_command.add_argument(
        "--out", type=Path, help="write the export to this file instead of stdout"
    )

    diagram_command = commands.add_parser(
        "diagram", help="export a module dependency diagram from an Atlas index"
    )
    diagram_command.add_argument("atlas", type=Path, help="directory produced by scan")
    diagram_command.add_argument(
        "--package", action="append", help="include this package and its descendants"
    )
    diagram_command.add_argument(
        "--format",
        choices=("mermaid", "svg", "html"),
        default="html",
        help="export format (default: html)",
    )
    diagram_command.add_argument("--out", type=Path, help="write export to this file")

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
        "impact", help="show callers, importers, tests, and routes affected by a symbol"
    )
    impact_command.add_argument(
        "target",
        help="symbol name (with --root), or project directory for the legacy --symbol form",
    )
    impact_command.add_argument(
        "--root", type=Path, help="repository to index for the selected symbol"
    )
    impact_command.add_argument(
        "--symbol",
        help="symbol name, qualified name, ID, or route path (legacy project-first form)",
    )
    impact_command.add_argument(
        "--depth",
        type=int,
        default=1,
        help="maximum dependency depth to traverse (default: 1)",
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
        "--scope",
        choices=("all", "production", "tests"),
        default="all",
        help="show all affected code, production code, or tests (default: all)",
    )
    impact_command.add_argument(
        "--format",
        choices=("terminal", "text", "markdown", "json", "html"),
        help="report format (defaults to terminal for --root, Markdown for legacy use)",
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
    impact_command.add_argument(
        "--output", type=Path, help="write the selected report format to a file"
    )
    impact_command.add_argument(
        "--html", type=Path, help="write a clickable HTML impact report"
    )

    duplicates_command = commands.add_parser(
        "duplicates", help="查找 Python 项目中的重复代码片段"
    )
    duplicates_command.add_argument("project", type=Path, help="要检查的项目目录")
    duplicates_command.add_argument(
        "--min-tokens",
        type=int,
        default=30,
        help="重复片段至少包含的代码令牌数（默认：30）",
    )
    duplicates_command.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="DIR",
        help="排除目录，可重复指定，也可写相对项目目录的路径",
    )
    duplicates_command.add_argument(
        "--html", type=Path, help="将并排对照报告写入指定 HTML 文件"
    )

    calls_command = commands.add_parser(
        "symbol-calls", help="查询 Python 函数的调用者和被调用函数"
    )
    calls_command.add_argument("project", type=Path, help="要检查的 Python 项目目录")
    calls_query = calls_command.add_mutually_exclusive_group(required=True)
    calls_query.add_argument("--symbol", help="函数名、限定名或符号 ID")
    calls_query.add_argument("--file", help="项目内 Python 文件路径；需同时指定 --line")
    calls_command.add_argument("--line", type=int, help="文件中的行号，用于按位置查询")
    calls_command.add_argument(
        "--direction",
        choices=("incoming", "outgoing", "both"),
        default="both",
        help="查询调用者、被调用函数或两者（默认：both）",
    )
    calls_command.add_argument(
        "--depth", type=int, choices=(1, 2), default=2, help="调用链展开层数（1 或 2）"
    )
    calls_command.add_argument(
        "--format", choices=("text", "json", "html"), default="text", help="输出格式"
    )
    calls_command.add_argument(
        "--out", type=Path, help="报告保存路径；HTML 格式建议指定此参数"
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


def _route_path(route: dict[str, object]) -> str:
    if route["resolved"]:
        return str(route["path"])
    expression = route["path_expression"] or "dynamic path expression"
    return f"UNRESOLVED ({expression})"


def _route_rows(routes: list[dict[str, object]]) -> list[list[str]]:
    rows = []
    for route in routes:
        methods = ", ".join(str(method) for method in route["methods"])
        prefix_chain = (
            f"prefix chain {' + '.join(str(prefix) for prefix in route['prefixes'])}"
            if route["prefixes"]
            else "—"
        )
        rows.append(
            [
                methods,
                _route_path(route),
                str(route["framework"]),
                str(route["handler_name"]),
                f"{route['source_path']}:{route['lineno']}",
                prefix_chain,
            ]
        )
    return rows


def _print_routes(routes: list[dict[str, object]]) -> None:
    if not routes:
        print("No statically discoverable FastAPI or Flask routes found.")
        return
    headers = ["Methods", "Path", "Framework", "Handler", "Source", "Prefixes"]
    rows = _route_rows(routes)
    widths = [
        max(len(header), *(len(row[index]) for row in rows))
        for index, header in enumerate(headers)
    ]

    def format_row(row: list[str]) -> str:
        return " | ".join(value.ljust(widths[index]) for index, value in enumerate(row))

    print(format_row(headers))
    print("-+-".join("-" * width for width in widths))
    for row in rows:
        print(format_row(row))


def _print_routes_markdown(routes: list[dict[str, object]]) -> None:
    if not routes:
        print("No statically discoverable FastAPI or Flask routes found.")
        return
    headers = ["Methods", "Path", "Framework", "Handler", "Source", "Prefixes"]
    print("| " + " | ".join(headers) + " |")
    print("| " + " | ".join("---" for _ in headers) + " |")
    for row in _route_rows(routes):
        cells = [value.replace("|", "\\|").replace("\n", " ") for value in row]
        print("| " + " | ".join(cells) + " |")


def _history_report(args: argparse.Namespace) -> dict[str, object]:
    history = GitHistory(args.repo)
    if args.history_action == "file":
        return history.file_history(args.path, limit=args.limit)
    if args.history_action == "commit":
        return history.commit(args.revision)
    if args.history_action == "blame":
        return history.blame(args.path, args.line, args.end)

    if args.atlas:
        index = json.loads((args.atlas / "index.json").read_text(encoding="utf-8"))
    else:
        index = index_project(args.repo)
    query = args.query
    matches = [
        symbol
        for symbol in index["symbols"]
        if query
        in {
            symbol["id"],
            symbol["name"],
            symbol["qualname"],
            f"{symbol['module']}.{symbol['qualname']}",
        }
        or query.casefold()
        in {
            value.casefold()
            for value in (
                symbol["id"],
                symbol["name"],
                symbol["qualname"],
                f"{symbol['module']}.{symbol['qualname']}",
            )
        }
    ]
    if not matches:
        raise ValueError(f"未找到符号：{query}")
    if len(matches) > 1:
        choices = "、".join(
            f"{symbol['qualname']}（{symbol['path']}:{symbol['lineno']}）"
            for symbol in matches[:8]
        )
        raise ValueError(f"符号名 {query!r} 有歧义，请使用限定名：{choices}")
    symbol = matches[0]
    report = history.file_history(
        symbol["path"],
        start=symbol.get("start_lineno", symbol["lineno"]),
        end=symbol["end_lineno"],
        limit=args.limit,
    )
    report["symbol"] = {
        "id": symbol["id"],
        "name": symbol["name"],
        "qualname": symbol["qualname"],
        "module": symbol["module"],
        "path": symbol["path"],
        "lineno": symbol["lineno"],
    }
    return report


def _print_history(report: dict[str, object]) -> None:
    if not report.get("available"):
        print(f"历史不可用：{report.get('reason', '未知原因')}")
        return
    symbol = report.get("symbol")
    if isinstance(symbol, dict):
        print(f"符号：{symbol['qualname']}（{symbol['path']}:{symbol['lineno']}）")
    commit = report.get("commit")
    if isinstance(commit, dict):
        print(f"提交：{commit['subject']}（{commit['hash']}）")
        for item in commit.get("files", []):
            print(f"\n{item['path']} +{item['additions']} -{item['deletions']}")
            if item.get("patch"):
                print(item["patch"], end="")
        return
    commits = report.get("commits")
    if isinstance(commits, list):
        for item in commits:
            paths = ", ".join(item.get("files", []))
            print(f"{item['short_hash']} {item['subject']} — {paths}")
        if not commits:
            print("未找到提交记录。")
        return
    blame = report.get("blame")
    if isinstance(blame, list):
        for item in blame:
            print(
                f"{item['line']:>5} {item['short_hash']} {item['author']}  {item['text']}"
            )


def _write_diagram(args: argparse.Namespace) -> None:
    directory = args.atlas.expanduser().resolve()
    if not directory.is_dir():
        raise ValueError(f"Atlas 目录不存在：{directory}")
    index = json.loads((directory / "index.json").read_text(encoding="utf-8"))
    graph = index.get("architecture") or build_graph(index)
    graph = filter_graph(graph, args.package)
    renders = {
        "html": ("html", lambda: render_diagram_html(graph)),
        "svg": ("svg", lambda: render_svg(graph)),
        "mermaid": ("mmd", lambda: render_mermaid(graph)),
        "mmd": ("mmd", lambda: render_mermaid(graph)),
    }
    extension, render = renders[args.format]
    output = (
        args.out.expanduser() if args.out else directory / f"architecture.{extension}"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render(), encoding="utf-8")
    print(f"已写入图表：{output}")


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
            _write_diagram(args)
            return 0
        if args.command == "history":
            report = _history_report(args)
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                _print_history(report)
            return 0
        if args.command == "routes":
            report = scan_routes(args.project)
            routes = report["routes"]
            pending = report["pending"]

            # Keep the existing Flask-only list available for its original formats.
            if (
                not routes
                and not pending
                and args.format in {"table", "markdown", "json"}
                and not args.out
                and not args.search
                and not args.method
                and not args.group
            ):
                legacy_routes = index_project(args.project)["routes"]
                if legacy_routes:
                    if args.format == "json":
                        print(json.dumps(legacy_routes, indent=2, ensure_ascii=False))
                    elif args.format == "markdown":
                        _print_routes_markdown(legacy_routes)
                    else:
                        _print_routes(legacy_routes)
                    return 0

            def matches(item: dict[str, object]) -> bool:
                if args.method and args.method.upper() not in item.get("methods", []):
                    return False
                if (
                    args.group
                    and args.group.casefold()
                    not in str(item.get("group", "")).casefold()
                ):
                    return False
                if args.search:
                    text = (
                        " ".join(
                            str(item.get(key) or "")
                            for key in (
                                "path",
                                "path_expression",
                                "expression",
                                "reason",
                                "handler_name",
                                "source_path",
                                "group",
                            )
                        )
                        + " "
                        + " ".join(item.get("tags", []))
                    )
                    if args.search.casefold() not in text.casefold():
                        return False
                return True

            report["routes"] = [item for item in routes if matches(item)]
            report["pending"] = [item for item in pending if matches(item)]
            html_output = None
            if args.format == "html" or args.out:
                html_output = (
                    (args.out or (args.project / "routes.html")).expanduser().resolve()
                )
                html_output.parent.mkdir(parents=True, exist_ok=True)
                html_output.write_text(render_route_map_html(report), encoding="utf-8")
            if args.format == "json":
                print(
                    json.dumps(
                        {"routes": report["routes"], "pending": report["pending"]},
                        indent=2,
                        ensure_ascii=False,
                    )
                )
            elif args.format == "markdown":
                print(render_route_map_markdown(report), end="")
            elif args.format == "html":
                print(f"已生成离线接口地图：{html_output}")
            else:
                print(render_route_map_text(report), end="")
            if html_output is not None and args.format != "html":
                print(f"已生成离线接口地图：{html_output}", file=sys.stderr)
            return 0
        if args.command == "env-guide":
            report = analyze_env_guide(args.project)
            print(render_env_guide_terminal(report), end="")
            example, guide = write_env_guide_reports(report, args.output)
            print(f"\n已生成 {example}")
            print(f"已生成 {guide}")
            return 0
        if args.command == "api-catalog":
            catalog = build_api_catalog(args.root, args.base_url)
            output = (
                args.html.expanduser().resolve()
                if args.html is not None
                else args.root.expanduser().resolve() / "api-catalog.html"
            )
            print(render_api_catalog_terminal(catalog), end="")
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(
                render_api_catalog_html(catalog, output), encoding="utf-8"
            )
            print(f"\nWrote API catalog HTML to {output}")
            return 0
        if args.command == "database-map":
            data = index_project(args.project)
            database_map = data["database_map"]
            if args.format == "json":
                contents = json.dumps(database_map, indent=2, ensure_ascii=False) + "\n"
            elif args.format == "mermaid":
                contents = render_database_map_mermaid(database_map)
            else:
                project = args.project.expanduser().resolve()
                root = (
                    Path(
                        os.path.relpath(project, args.out.expanduser().resolve().parent)
                    )
                    if args.out
                    else Path(os.path.relpath(project, Path.cwd()))
                )
                contents = render_database_map_html(database_map, root.as_posix())
            if args.out:
                output = args.out.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(contents, encoding="utf-8")
                print(f"Wrote {output}")
            else:
                print(contents, end="")
            return 0
        if args.command == "diagram":
            from .architecture import build_graph, filter_graph
            from .architecture.render import render_html, render_mermaid, render_svg

            atlas = args.atlas.expanduser().resolve()
            index = json.loads((atlas / "index.json").read_text(encoding="utf-8"))
            graph = index.get("architecture") or build_graph(index)
            graph = filter_graph(graph, args.package)
            render = {
                "mermaid": render_mermaid,
                "svg": render_svg,
                "html": render_html,
            }[args.format]
            contents = render(graph)
            if args.out:
                output = args.out.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(contents, encoding="utf-8")
                print(f"Wrote {output}")
            else:
                print(contents, end="")
            return 0
        if args.command == "history":
            history = GitHistory(args.repo)
            if args.history_command == "file":
                result = history.file_history(
                    args.path, start=args.start, end=args.end, limit=args.limit
                )
            elif args.history_command == "symbol":
                index = index_project(args.repo)
                matches = [
                    symbol
                    for symbol in index["symbols"]
                    if args.symbol in {symbol["id"], symbol["name"], symbol["qualname"]}
                    or args.symbol.casefold()
                    in {symbol["name"].casefold(), symbol["qualname"].casefold()}
                ]
                if len(matches) != 1:
                    result = {
                        "available": False,
                        "reason": f"Expected one symbol named {args.symbol!r}, found {len(matches)}.",
                        "symbol": None,
                        "commits": [],
                    }
                else:
                    symbol = matches[0]
                    result = history.file_history(
                        symbol["path"],
                        start=symbol.get("start_lineno", symbol["lineno"]),
                        end=symbol["end_lineno"],
                        limit=args.limit,
                    )
                    result["symbol"] = {
                        "id": symbol["id"],
                        "name": symbol["name"],
                        "qualname": symbol["qualname"],
                        "path": symbol["path"],
                        "lineno": symbol["lineno"],
                        "end_lineno": symbol["end_lineno"],
                    }
            elif args.history_command == "commit":
                result = history.commit(args.revision)
            else:
                result = history.blame(args.path, args.line, args.end_line)
            if args.json:
                print(json.dumps(result, indent=2, ensure_ascii=False))
            elif args.history_command in {"file", "symbol"}:
                print(
                    f"History for {result.get('path') or args.path if args.history_command == 'file' else result.get('symbol', {}).get('qualname', args.symbol)}"
                )
                if not result.get("available"):
                    print(result.get("reason") or "History unavailable.")
                for commit in result.get("commits", []):
                    print(f"{commit.get('short_hash', '')} {commit.get('subject', '')}")
            else:
                print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0
        if args.command == "review":
            report = analyze(args.repo, args.base, args.head)
            print(render_terminal(report), end="")
            for path, render in (
                (args.html, render_review_html),
                (args.markdown, render_checklist),
            ):
                if path is not None:
                    output = path.expanduser()
                    output.parent.mkdir(parents=True, exist_ok=True)
                    output.write_text(render(report), encoding="utf-8")
                    print(f"Wrote {output}")
            return 0
        if args.command == "impact":
            legacy_invocation = args.symbol is not None
            if legacy_invocation:
                if args.root is not None:
                    parser.error("use either --root SYMBOL or PROJECT --symbol SYMBOL")
                if args.html is not None or args.format == "html":
                    report = analyze_impact_report(
                        args.target,
                        args.symbol,
                        depth=args.depth,
                        scope=args.scope,
                    )
                    output = render_impact_html(report)
                else:
                    report = analyze_impact(
                        args.target,
                        args.symbol,
                        depth=args.depth,
                        direction=args.direction,
                        package=args.package,
                        file_type=args.file_type,
                        kind=args.kind,
                        changed=args.changed,
                    )
                    format_name = args.format or "markdown"
                    legacy_renderers = {
                        "markdown": render_markdown,
                        "json": render_json,
                        "text": render_text,
                        "terminal": render_text,
                    }
                    render = legacy_renderers.get(format_name)
                    if render is None:
                        parser.error(
                            "unsupported output format for the legacy impact command"
                        )
                    output = render(report)
            else:
                if args.root is None:
                    parser.error("provide --root REPO when selecting a symbol")
                if args.html is not None and args.format not in (None, "html"):
                    parser.error("--html cannot be combined with a non-HTML --format")
                report = analyze_impact_report(
                    args.root,
                    args.target,
                    depth=args.depth,
                    scope=args.scope,
                )
                format_name = (
                    "html" if args.html is not None else (args.format or "terminal")
                )
                renderers = {
                    "terminal": render_impact_terminal,
                    "text": render_impact_terminal,
                    "json": render_impact_json,
                    "html": render_impact_html,
                }
                if format_name not in renderers:
                    parser.error("symbol-first impact supports terminal, JSON, or HTML")
                output = renderers[format_name](report)

            output_path = args.html or args.output
            if output_path is not None:
                output_path = output_path.expanduser()
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_text(output, encoding="utf-8")
                print(f"Wrote {output_path}")
            else:
                print(output, end="")
            return 0
        if args.command == "duplicates":
            root = args.project.expanduser().resolve()
            groups = find_duplicates(
                root,
                min_tokens=args.min_tokens,
                exclude_dirs=args.exclude,
            )
            if not groups:
                print("未发现达到最小长度的重复代码片段。")
            else:
                print(f"发现 {len(groups)} 组重复代码片段：")
                for index, group in enumerate(groups, start=1):
                    label = "完全重复" if group.kind == "exact" else "仅忽略空白后重复"
                    print(
                        f"{index}. {label}，{group.token_count} 个代码令牌，"
                        f"{len(group.occurrences)} 处"
                    )
                    for occurrence in group.occurrences:
                        print(
                            f"   {occurrence.path}:{occurrence.start_line}-"
                            f"{occurrence.end_line}"
                        )
            if args.html is not None:
                output = args.html.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(
                    render_duplicates_html(groups, root), encoding="utf-8"
                )
                print(f"已写入 HTML 报告：{output}")
            return 0
        if args.command == "symbol-calls":
            report = analyze_symbol_calls(
                args.project,
                symbol=args.symbol,
                file=args.file,
                line=args.line,
                direction=args.direction,
                depth=args.depth,
            )
            if args.format == "html":
                rendered = render_symbol_calls_html(report, args.project)
            elif args.format == "json":
                rendered = render_symbol_calls_json(report)
            else:
                rendered = render_symbol_calls_text(report)
            if args.out:
                output = args.out.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(rendered, encoding="utf-8")
                print(f"已写入报告：{output}")
            else:
                print(rendered, end="")
            return 0
        if args.command == "serve":
            _serve(args.atlas, args.host, args.port)
            return 0
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return 2


def endpoint_main(argv: list[str] | None = None) -> int:
    """Run the focused endpoint list and source inspection command."""
    parser = argparse.ArgumentParser(
        prog="atlas-endpoints", description="查看项目中的 HTTP 路由和处理函数。"
    )
    commands = parser.add_subparsers(dest="action", required=True)
    list_command = commands.add_parser("list", help="列出发现的 HTTP 路由")
    list_command.add_argument("project", type=Path, help="Python 项目目录")
    list_command.add_argument(
        "--format", choices=("text", "json"), default="text", help="输出格式"
    )
    show_command = commands.add_parser("show", help="查看路由处理函数和直接调用")
    show_command.add_argument("project", type=Path, help="Python 项目目录")
    show_command.add_argument("--method", required=True, help="HTTP 方法")
    show_command.add_argument("--path", required=True, help="路由路径")
    show_command.add_argument(
        "--format", choices=("text", "json"), default="text", help="输出格式"
    )

    args = parser.parse_args(argv)
    try:
        data = index_project(args.project)
        if args.action == "list":
            routes = data["routes"]
            if args.format == "json":
                print(json.dumps(routes, ensure_ascii=False, indent=2))
            else:
                for route in routes:
                    methods = ", ".join(route["methods"])
                    path = route["path"] or route["path_expression"] or "<动态路径>"
                    print(
                        f"{methods:<12} {path}  {route['source_path']}:{route['lineno']}"
                    )
            return 0

        matches = [
            route
            for route in data["routes"]
            if args.method.upper() in route["methods"] and route["path"] == args.path
        ]
        if len(matches) != 1:
            raise ValueError(f"未找到唯一匹配的路由：{args.method.upper()} {args.path}")
        route = matches[0]
        symbols = {symbol["id"]: symbol for symbol in data["symbols"]}
        handler = symbols.get(route["handler"])
        if not handler:
            raise ValueError(f"路由处理函数未找到：{route['handler_name']}")
        callees = []
        for reference in data["references"]:
            if (
                reference.get("from") != handler["id"]
                or reference.get("kind") != "call"
            ):
                continue
            target = (
                symbols.get(reference.get("to")) if reference.get("resolved") else None
            )
            callees.append(
                {
                    "name": target["name"] if target else reference["target"],
                    "status": reference.get("confidence", "unresolved")
                    if reference.get("resolved")
                    else "unresolved",
                    "symbol": target,
                    "path": reference["path"],
                    "line": reference["line"],
                    "source": reference.get("call_source", reference.get("source", "")),
                }
            )
        report = {"route": route, "handler": handler, "callees": callees}
        if args.format == "json":
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(
                f"{args.method.upper()} {args.path} → {handler['qualname']} "
                f"（{handler['path']}:{handler['lineno']}）"
            )
            for callee in callees:
                print(
                    f"  {callee['name']}（{callee['status']}，"
                    f"{callee['path']}:{callee['line']}）"
                )
        return 0
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return 2
