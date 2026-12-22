from __future__ import annotations

import argparse
import json
import os
import posixpath
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from atlas.affected import analyze as analyze_affected
from atlas.affected import render_json as render_affected_json
from atlas.affected import render_terminal as render_affected_terminal
from atlas.api_diff import compare as compare_api_versions
from atlas.api_diff import render_markdown as render_api_diff_markdown
from atlas.api_diff import render_terminal as render_api_diff_terminal
from atlas.api_route_map import (
    render_html as render_route_map_html,
)
from atlas.api_route_map import (
    render_markdown as render_route_map_markdown,
)
from atlas.api_route_map import (
    render_terminal as render_route_map_terminal,
)
from atlas.api_route_map import (
    scan_routes,
)
from atlas.architecture_report import generate as generate_architecture_report
from atlas.callers import analyze as analyze_callers
from atlas.callers import render_html as render_callers_html
from atlas.callers import render_text as render_callers_text
from atlas.change_hotspots import analyze as analyze_change_hotspots
from atlas.change_hotspots import render_html as render_change_hotspots_html
from atlas.change_impact import (
    analyze as analyze_change_impact,
)
from atlas.change_impact import (
    render_changed_symbols_json,
    render_changed_symbols_terminal,
)
from atlas.change_impact import (
    render_html as render_change_impact_html,
)
from atlas.change_impact import (
    render_terminal as render_change_impact_terminal,
)
from atlas.change_impact_query import analyze as analyze_change_impact_query
from atlas.change_impact_query import (
    render_markdown as render_change_impact_query_markdown,
)
from atlas.change_impact_query import render_text as render_change_impact_query_text
from atlas.change_review_map import (
    analyze as analyze_change_review_map,
)
from atlas.change_review_map import (
    render_markdown as render_change_review_map_markdown,
)
from atlas.changed_files_test_map import analyze as analyze_changed_files_test_map
from atlas.changed_files_test_map import (
    render_markdown as render_changed_files_test_map_markdown,
)
from atlas.changed_files_test_map import (
    render_terminal as render_changed_files_test_map_terminal,
)
from atlas.config_usage import analyze as analyze_config_usage
from atlas.config_usage import filter_report as filter_config_usage_report
from atlas.dead_code_candidates import analyze as analyze_dead_code_candidates
from atlas.dead_code_candidates import render_csv as render_dead_code_candidates_csv
from atlas.dead_code_candidates import render_html as render_dead_code_candidates_html
from atlas.duplicate_blocks import find_duplicates
from atlas.duplicate_blocks import render_html as render_duplicates_html
from atlas.env_guide import analyze as analyze_env_guide
from atlas.env_guide import render_terminal as render_env_guide_terminal
from atlas.env_guide import write_reports as write_env_guide_reports
from atlas.env_map import analyze as analyze_env_map
from atlas.env_map import render_terminal as render_config_usage_terminal
from atlas.env_map import render_terminal as render_env_map_terminal
from atlas.env_map import write_reports as write_env_map_reports
from atlas.file_history import analyze as analyze_file_history
from atlas.git_ownership import analyze as analyze_git_ownership
from atlas.git_ownership import render_html as render_git_ownership_html
from atlas.git_ownership import render_text as render_git_ownership_text
from atlas.history_view import analyze as analyze_history_view
from atlas.history_view import render_html as render_history_view_html
from atlas.history_view import render_text as render_history_view_text
from atlas.impact_explorer import analyze as analyze_impact
from atlas.impact_explorer import render_json, render_markdown, render_text
from atlas.impact_report import analyze as analyze_impact_report
from atlas.impact_report import render_html as render_impact_html
from atlas.impact_report import render_json as render_impact_json
from atlas.impact_report import render_terminal as render_impact_terminal
from atlas.large_file_report import analyze as analyze_large_file_report
from atlas.large_file_report import render_html as render_large_file_report_html
from atlas.module_change_impact import analyze as analyze_module_change_impact
from atlas.module_change_impact import analyze_git as analyze_git_module_change_impact
from atlas.module_change_impact import (
    render_json as render_module_change_impact_json,
)
from atlas.module_change_impact import (
    render_markdown as render_module_change_impact_markdown,
)
from atlas.module_change_impact import (
    render_text as render_module_change_impact_text,
)
from atlas.module_guide import analyze as analyze_module_guide
from atlas.module_guide import render_json as render_module_guide_json
from atlas.module_guide import render_markdown as render_module_guide_markdown
from atlas.module_overview import analyze as analyze_module_overview
from atlas.module_overview import render_markdown as render_module_overview_markdown
from atlas.module_overview import render_terminal as render_module_overview_terminal
from atlas.module_reference import generate_module_reference
from atlas.reading_tours import (
    add_range_step,
    add_symbol_step,
    create_tour,
    list_tours,
    load_tour,
    move_step,
    remove_step,
    update_step,
)
from atlas.reading_tours import (
    export_html as export_tour_html,
)
from atlas.repository_tour import analyze as analyze_repository_tour
from atlas.repository_tour import render_json as render_repository_tour_json
from atlas.repository_tour import render_markdown as render_repository_tour_markdown
from atlas.revision_dependency_diff import (
    analyze_git as analyze_revision_dependency_diff_git,
)
from atlas.revision_dependency_diff import (
    render_markdown as render_revision_dependency_diff_markdown,
)
from atlas.revision_dependency_diff import (
    render_text as render_revision_dependency_diff_text,
)
from atlas.signature_diff import compare as compare_signature_versions
from atlas.signature_diff import render_json as render_signature_json
from atlas.signature_diff import render_markdown as render_signature_markdown
from atlas.signature_diff import render_terminal as render_signature_terminal
from atlas.symbol_calls import (
    analyze as analyze_symbol_calls,
)
from atlas.symbol_calls import analyze_path as analyze_symbol_call_path
from atlas.symbol_calls import (
    render_html as render_symbol_calls_html,
)
from atlas.symbol_calls import render_json as render_symbol_call_path_json
from atlas.symbol_calls import (
    render_json as render_symbol_calls_json,
)
from atlas.symbol_calls import render_path_text as render_symbol_call_path_text
from atlas.symbol_calls import (
    render_text as render_symbol_calls_text,
)
from atlas.symbol_context_pack import analyze as analyze_symbol_context_pack
from atlas.symbol_context_pack import (
    render_markdown as render_symbol_context_pack_markdown,
)
from atlas.symbol_impact_report import analyze as analyze_symbol_impact_report
from atlas.symbol_impact_report import render_markdown as render_symbol_impact_markdown
from atlas.symbol_impact_report import render_text as render_symbol_impact_text
from atlas.symbol_query import analyze as analyze_symbol_query
from atlas.symbol_query import render_json as render_symbol_query_json
from atlas.symbol_query import render_text as render_symbol_query_text
from atlas.symbol_search import search as search_symbols
from atlas.symbol_search.render import render_html as render_symbol_search_html
from atlas.symbol_search.render import render_json as render_symbol_search_json
from atlas.symbol_usage import analyze as analyze_symbol_usage
from atlas.symbol_usage import render_markdown as render_symbol_usage_markdown
from atlas.todo_browser import filter_todos
from atlas.todo_browser import scan_todos as scan_todo_browser
from atlas.todo_map import scan_todos as scan_todo_map
from atlas.todo_map.render import render_html as render_todo_map_html
from atlas.todo_map.render import render_json as render_todo_map_json
from atlas.todo_map.render import render_markdown as render_todo_map_markdown
from atlas.todo_map.render import render_terminal as render_todo_map_terminal
from atlas.traceback_source import analyze as analyze_traceback_source
from atlas.traceback_source import render_markdown as render_traceback_markdown
from atlas.traceback_source import render_terminal as render_traceback_terminal
from atlas.working_tree_impact import analyze as analyze_working_tree_impact
from atlas.working_tree_impact import (
    render_checklist as render_working_tree_impact_checklist,
)
from atlas.working_tree_impact import render_text as render_working_tree_impact_text

from . import __version__
from .api_catalog import (
    build_api_catalog,
)
from .api_catalog import (
    render_html as render_api_catalog_html,
)
from .api_catalog import (
    render_terminal as render_api_catalog_terminal,
)
from .architecture import build_graph
from .database_map_render import render_html as render_database_map_html
from .database_map_render import render_mermaid as render_database_map_mermaid
from .history import GitHistory
from .indexer import _read_atlas_index, incremental_index, index_project, scan
from .review_risk import analyze
from .review_risk.render import (
    render_checklist,
    render_terminal,
)
from .review_risk.render import (
    render_html as render_review_html,
)


class _ChineseArgumentParser(argparse.ArgumentParser):
    def __init__(self, *args: object, **kwargs: object) -> None:
        self.chinese_errors = kwargs.pop("chinese_errors", False)
        kwargs["add_help"] = False
        super().__init__(*args, **kwargs)
        self._positionals.title = "位置参数"
        self._optionals.title = "选项"
        self.add_argument("-h", "--help", action="help", help="显示此帮助信息并退出")

    def format_help(self) -> str:
        return (
            super()
            .format_help()
            .replace("usage: ", "用法：", 1)
            .replace("位置参数:", "位置参数：")
            .replace("选项:", "选项：")
        )

    def format_usage(self) -> str:
        return super().format_usage().replace("usage: ", "用法：", 1)

    def error(self, message: str) -> None:
        if not self.chinese_errors:
            super().error(message)
            return
        if message.startswith("argument "):
            argument, _, detail = message.removeprefix("argument ").partition(": ")
            message = f"参数 {argument}：{detail}"
        message = (
            message.replace("the following arguments are required: ", "缺少必需参数：")
            .replace("unrecognized arguments: ", "无法识别的参数：")
            .replace("expected one argument", "需要一个参数值")
            .replace("invalid choice: ", "无效选项：")
            .replace("ignored explicit argument ", "不接受显式参数值：")
        )
        if " (choose from " in message:
            message = (
                message.replace(" (choose from ", "（可选值：").removesuffix(")") + "）"
            )
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}：错误：{message}\n")


def _nonnegative_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("必须为非负整数") from error
    if number < 0:
        raise argparse.ArgumentTypeError("必须为非负整数")
    return number


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("必须为正整数") from error
    if number <= 0:
        raise argparse.ArgumentTypeError("必须为正整数")
    return number


def _tracked_working_tree_paths(repo: Path) -> list[str]:
    paths: set[str] = set()
    for diff_options in (("--cached",), ()):
        result = subprocess.run(
            [
                "git",
                "-C",
                str(repo.expanduser().resolve()),
                "diff",
                *diff_options,
                "--name-only",
                "-z",
                "--no-renames",
                "--diff-filter=ACDMRTUXB",
                "--",
            ],
            capture_output=True,
            check=False,
        )
        if result.returncode:
            detail = os.fsdecode(result.stderr).strip()
            raise ValueError(
                f"无法读取工作区变更：{detail or repo}。请确认 --repo 指向 Git 仓库目录；"
                "如项目尚未初始化 Git，请先运行 git init。"
            )
        paths.update(os.fsdecode(path) for path in result.stdout.split(b"\0") if path)
    return sorted(paths)


def _collect_change_impact_query_files(
    repo: Path, paths: list[str], index_path: Path | None
) -> tuple[list[dict[str, object]], list[dict[str, str]], list[tuple[str, object]]]:
    reports: list[dict[str, object]] = []
    unavailable: list[dict[str, str]] = []
    entries: list[tuple[str, object]] = []
    for path in paths:
        try:
            report = analyze_change_impact_query(
                repo, file_query=path, index_path=index_path
            )
        except ValueError as error:
            prefix = "索引中未找到文件："
            if not str(error).startswith(prefix):
                raise
            target_path = str(error)[len(prefix) :]
            message = (
                f"该文件未收录于现有 Atlas 索引，无法分析：{target_path}。"
                "请先运行 scan 更新索引后重试。"
            )
            item = {"path": target_path, "message": message}
            unavailable.append(item)
            entries.append(("unavailable", item))
            continue
        reports.append(report)
        entries.append(("report", report))
    return reports, unavailable, entries


def _render_change_impact_query_entries(
    entries: list[tuple[str, object]], format_name: str, message: str | None = None
) -> str:
    if not entries:
        if format_name == "markdown":
            title = "工作区变更影响查询" if message else "变更影响查询"
            return f"# {title}\n\n{message or '没有可分析的文件。'}\n"
        return f"{message or '没有可分析的文件。'}\n"

    rendered: list[str] = []
    for entry_type, value in entries:
        if entry_type == "report":
            report = value
            if not isinstance(report, dict):
                raise TypeError("变更影响查询报告格式无效")
            if format_name == "markdown":
                rendered.append(render_change_impact_query_markdown(report))
            else:
                rendered.append(render_change_impact_query_text(report))
            continue

        item = value
        if not isinstance(item, dict):
            raise TypeError("变更影响查询缺失文件格式无效")
        path = str(item["path"])
        unavailable_message = str(item["message"])
        if format_name == "markdown":
            rendered.append(f"# 变更影响：{path}\n\n{unavailable_message}\n")
        else:
            rendered.append(f"变更影响查询：{path}\n  {unavailable_message}\n")
    return "\n".join(rendered)


def _change_impact_query_json(
    mode: str,
    reports: list[dict[str, object]],
    unavailable: list[dict[str, str]],
    *,
    message: str = "",
) -> str:
    result: dict[str, object] = {
        "mode": mode,
        "reports": reports,
        "unavailable": unavailable,
    }
    if message:
        result["message"] = message
    return json.dumps(result, ensure_ascii=False, indent=2) + "\n"


def _impact_root_from_cwd() -> Path:
    current = Path.cwd().resolve()
    try:
        result = subprocess.run(
            ["git", "-C", str(current), "rev-parse", "--show-toplevel"],
            capture_output=True,
            check=False,
            text=True,
        )
    except OSError:
        return current
    if result.returncode or not result.stdout.strip():
        return current
    return Path(result.stdout.strip()).expanduser().resolve()


def _parser() -> argparse.ArgumentParser:
    parser = _ChineseArgumentParser(
        prog="codebase-atlas",
        description="在本机扫描代码项目并浏览索引，不上传源码。",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"codebase-atlas {__version__}",
        help="显示版本号并退出",
    )
    commands = parser.add_subparsers(
        dest="command", required=True, parser_class=_ChineseArgumentParser
    )

    scan_command = commands.add_parser("scan", help="为项目生成本地 Atlas 索引")
    scan_command.add_argument("project", type=Path, help="要索引的项目目录")
    scan_command.add_argument(
        "--out",
        type=Path,
        default=Path(".atlas"),
        help="索引输出目录（默认：.atlas）",
    )

    incremental_command = commands.add_parser(
        "incremental-index", help="同步已有索引中的新增、修改和删除源文件"
    )
    incremental_command.add_argument("project", type=Path, help="要更新的项目目录")
    incremental_command.add_argument(
        "--atlas",
        type=Path,
        default=Path(".atlas"),
        help="已有 Atlas 目录或 index.json 文件（默认：.atlas）",
    )
    incremental_command.add_argument(
        "--path",
        type=Path,
        action="append",
        dest="paths",
        help="仅刷新项目内指定文件或目录，并同步其中的删除；可重复指定（默认：整个项目）",
    )
    incremental_command.add_argument(
        "--force", action="store_true", help="强制重新解析所选范围内的源文件"
    )
    incremental_command.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="输出格式（默认：text）",
    )

    affected_command = commands.add_parser(
        "affected", help="查看最近一次增量索引涉及的文件和符号"
    )
    affected_command.add_argument("project", type=Path, help="项目目录")
    affected_command.add_argument(
        "--atlas",
        type=Path,
        default=Path(".atlas"),
        help="已有 Atlas 目录或 index.json 文件（默认：.atlas）",
    )
    affected_command.add_argument(
        "--format",
        choices=("table", "json"),
        default="table",
        help="输出格式（默认：table）",
    )

    module_overview_command = commands.add_parser(
        "module-overview", help="从已有索引生成模块与语言概览"
    )
    module_overview_command.add_argument(
        "--atlas",
        type=Path,
        default=Path(".atlas"),
        help="已有 Atlas 目录或 index.json 文件（默认：.atlas）",
    )
    module_overview_command.add_argument(
        "--output", type=Path, help="将 Markdown 概览保存到指定路径（默认输出到终端）"
    )

    search_command = commands.add_parser(
        "search",
        help="在已有 Atlas 索引中搜索符号、文件或源码正文",
        description="按名称片段、字符序列或正文搜索索引，显示路径、行号及源码片段。",
    )
    search_command.add_argument(
        "query", metavar="搜索词", help="名称片段、字符序列或源码正文"
    )
    search_command.add_argument(
        "--atlas",
        type=Path,
        default=Path(".atlas"),
        help="scan 生成的索引目录或 index.json 文件（默认：.atlas）",
    )
    search_command.add_argument(
        "--mode",
        choices=("symbol", "text"),
        default="symbol",
        help="搜索模式：symbol（符号名称）或 text（源码正文；默认：symbol）",
    )
    search_command.add_argument(
        "--kind",
        choices=("class", "function", "method", "file", "类", "函数", "方法", "文件"),
        help="按类型筛选：类、函数、方法或文件",
    )
    search_command.add_argument(
        "--path", metavar="路径", help="按项目相对路径筛选，支持路径子串或 glob 模式"
    )
    search_command.add_argument(
        "--language",
        choices=("python", "rust", "py", "rs"),
        help="按语言筛选：python（别名 py）或 rust（别名 rs）",
    )
    search_command.add_argument(
        "--context",
        type=_nonnegative_int,
        metavar="行数",
        help="匹配位置前后各显示的上下文行数，必须为非负整数（省略时保留默认片段）",
    )
    search_command.add_argument(
        "--limit", type=int, default=20, help="最多显示的结果数（默认：20）"
    )
    search_command.add_argument(
        "--format",
        choices=("text", "json", "html"),
        default="text",
        help="输出格式：text（文本）、json（JSON）或 html（离线阅读页；默认：text）",
    )
    search_command.add_argument(
        "--output",
        type=Path,
        help="将所选格式写入文件（默认输出到终端）",
    )

    symbol_query_command = commands.add_parser(
        "symbol-query",
        help="搜索符号定义并可选显示调用位置",
        description="在已有 Atlas 索引中搜索符号定义，可精确匹配、按路径筛选并显示调用位置。",
    )
    symbol_query_command.add_argument(
        "query",
        metavar="搜索词",
        help=(
            "默认按名称片段或字符序列搜索（不区分大小写）；"
            "--exact 时使用完整名称、限定名、module.qualname 或符号 ID"
        ),
    )
    symbol_query_command.add_argument(
        "--atlas",
        type=Path,
        required=True,
        help="已有 Atlas 索引目录或 index.json 文件",
    )
    symbol_query_command.add_argument(
        "--kind",
        choices=(
            "class",
            "function",
            "method",
            "file",
            "类",
            "函数",
            "方法",
            "文件",
        ),
        help="按类型筛选：类、函数、方法或文件",
    )
    symbol_query_command.add_argument(
        "--limit", type=int, default=20, help="最多显示的结果数（默认：20）"
    )
    symbol_query_command.add_argument(
        "--exact",
        action="store_true",
        help="精确匹配完整名称、限定名、module.qualname 或符号 ID（区分大小写）",
    )
    symbol_query_command.add_argument(
        "--path",
        help="按项目相对路径片段或 glob 筛选（可用于区分同名符号）",
    )
    symbol_query_command.add_argument(
        "--calls",
        action="store_true",
        dest="with_calls",
        help="在符号定义后附加调用位置",
    )
    symbol_query_command.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="输出格式：text（文本）或 json（JSON；默认：text）",
    )

    symbol_usage_command = commands.add_parser(
        "symbol-usage", help="查询已索引符号的定义与引用位置，并导出 Markdown 报告"
    )
    symbol_usage_command.add_argument(
        "symbol", help="函数、类或方法名称、限定名或符号 ID"
    )
    symbol_usage_command.add_argument(
        "--atlas",
        type=Path,
        required=True,
        help="已有 Atlas 索引目录或 index.json 文件",
    )
    symbol_usage_command.add_argument(
        "--output", type=Path, help="将 Markdown 报告写入文件（默认输出到终端）"
    )

    symbol_context_command = commands.add_parser(
        "symbol-context",
        help="为函数或类型生成定义与直接引用的 Markdown 上下文包",
    )
    symbol_context_command.add_argument("symbol", help="符号名称、限定名或符号 ID")
    symbol_context_command.add_argument(
        "--atlas",
        type=Path,
        required=True,
        help="已有 Atlas 索引目录或 index.json 文件",
    )
    symbol_context_command.add_argument(
        "--path", help="按项目相对路径筛选并选择同名定义"
    )
    symbol_context_command.add_argument(
        "--line", type=_positive_int, help="按定义行号进一步选择（需同时指定 --path）"
    )
    symbol_context_command.add_argument(
        "--output", type=Path, help="将 Markdown 上下文包写入文件（默认输出到终端）"
    )

    tour_command = commands.add_parser("tour", help="编排并导出源码阅读路线")
    tour_commands = tour_command.add_subparsers(
        dest="tour_command", required=True, parser_class=_ChineseArgumentParser
    )
    tour_create = tour_commands.add_parser("create", help="创建一条源码阅读路线")
    tour_create.add_argument("project", type=Path, help="项目目录")
    tour_create.add_argument("name", help="路线名称")
    tour_create.add_argument(
        "--out", type=Path, help="路线 JSON 路径（默认：项目/reading_tours/名称.json）"
    )

    tour_add = tour_commands.add_parser("add", help="向路线添加函数、类或文件行范围")
    tour_add.add_argument("project", type=Path, help="项目目录")
    tour_add.add_argument("tour", help="路线名称或 JSON 文件路径")
    add_target = tour_add.add_mutually_exclusive_group(required=True)
    add_target.add_argument("--symbol", help="已索引的函数、类或符号名称")
    add_target.add_argument(
        "--file", help="项目内源码文件路径；需同时提供 --start 和 --end"
    )
    tour_add.add_argument(
        "--start", type=int, help="文件行范围起始行（从 1 开始，含该行）"
    )
    tour_add.add_argument(
        "--end", type=int, help="文件行范围结束行（从 1 开始，含该行）"
    )
    tour_add.add_argument("--path-filter", help="符号重名时按源码路径缩小匹配范围")
    tour_add.add_argument("--title", help="步骤标题（默认使用符号名或源码位置）")
    tour_add.add_argument(
        "-e", "--explanation", required=True, help="这一步的简体中文讲解"
    )

    tour_list = tour_commands.add_parser("list", help="列出路线，或查看某条路线的步骤")
    tour_list.add_argument("project", type=Path, help="项目目录")
    tour_list.add_argument("tour", nargs="?", help="路线名称或 JSON 文件路径")

    tour_move = tour_commands.add_parser("move", help="调整路线步骤顺序")
    tour_move.add_argument("project", type=Path, help="项目目录")
    tour_move.add_argument("tour", help="路线名称或 JSON 文件路径")
    tour_move.add_argument("step", type=int, help="要移动的步骤序号（从 1 开始）")
    tour_move.add_argument(
        "--to", type=int, required=True, help="移动到第几步（从 1 开始）"
    )

    tour_edit = tour_commands.add_parser("edit", help="修改路线步骤的讲解或标题")
    tour_edit.add_argument("project", type=Path, help="项目目录")
    tour_edit.add_argument("tour", help="路线名称或 JSON 文件路径")
    tour_edit.add_argument("step", type=int, help="要修改的步骤序号（从 1 开始）")
    tour_edit.add_argument("-e", "--explanation", help="新的简体中文讲解")
    tour_edit.add_argument("--title", help="新的步骤标题")

    tour_remove = tour_commands.add_parser("remove", help="从路线中移除步骤")
    tour_remove.add_argument("project", type=Path, help="项目目录")
    tour_remove.add_argument("tour", help="路线名称或 JSON 文件路径")
    tour_remove.add_argument("step", type=int, help="要移除的步骤序号（从 1 开始）")

    tour_export = tour_commands.add_parser("export", help="导出独立离线 HTML 阅读页")
    tour_export.add_argument("project", type=Path, help="项目目录")
    tour_export.add_argument("tour", help="路线名称或 JSON 文件路径")
    tour_export.add_argument(
        "--out", type=Path, help="HTML 输出路径（默认：路线同名 .html）"
    )

    routes_command = commands.add_parser(
        "routes",
        aliases=["api-route-map"],
        help="扫描 FastAPI 和 Flask 路由并生成可点击的接口地图",
    )
    routes_command.add_argument("project", type=Path, help="要扫描的 Python 项目目录")
    routes_command.add_argument(
        "--format",
        choices=("table", "json", "markdown", "html"),
        default="table",
        help="输出格式（默认：table）",
    )
    routes_format = routes_command.add_mutually_exclusive_group()
    routes_format.add_argument(
        "--json",
        dest="legacy_json",
        action="store_true",
        help="按兼容格式输出路由列表 JSON",
    )
    routes_format.add_argument(
        "--markdown",
        dest="format",
        action="store_const",
        const="markdown",
        help="输出 Markdown 表格",
    )
    routes_command.add_argument("--out", type=Path, help="HTML 报告输出路径")
    routes_command.add_argument("--html", type=Path, help="同时生成离线 HTML 接口地图")
    routes_command.add_argument("--path", help="仅显示路径包含此文本的接口")
    routes_command.add_argument("--method", help="仅显示指定方法，例如 GET")
    routes_command.add_argument("--tag", help="仅显示含有指定标签的接口")
    routes_command.add_argument("--group", help="仅显示指定路由器分组的接口")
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

    env_map_command = commands.add_parser(
        "env-map", help="扫描 Python 环境变量读取位置并生成可搜索配置清单"
    )
    env_map_command.add_argument("project", type=Path, help="要扫描的 Python 项目目录")
    env_map_command.add_argument(
        "--output",
        type=Path,
        default=Path(".atlas/env-map"),
        help="报告输出目录（默认：.atlas/env-map）",
    )

    config_usage_command = commands.add_parser(
        "config-usage", help="查找环境变量在 Python 源码中的读取位置和默认值"
    )
    config_usage_command.add_argument(
        "project", type=Path, help="要扫描的 Python 项目目录"
    )
    config_usage_command.add_argument(
        "--name", metavar="变量名", help="只查看指定的环境变量名"
    )
    config_usage_command.add_argument(
        "--output",
        "--out",
        dest="output",
        type=Path,
        help="将中文结果保存到指定文件（默认输出到终端）",
    )

    todo_map_command = commands.add_parser(
        "todo-map", help="扫描待办标记并生成可点击的源码清单"
    )
    todo_map_command.add_argument("project", type=Path, help="要扫描的项目目录")
    todo_map_command.add_argument(
        "--marker",
        action="append",
        metavar="标记",
        help="追加自定义待办标记词，可重复指定；始终包含 TODO、FIXME 和 HACK",
    )
    todo_map_command.add_argument(
        "--tag", action="append", metavar="标记", help="仅显示指定标记，可重复指定"
    )
    todo_map_command.add_argument("--path", help="仅显示路径包含此文本的待办")
    todo_map_command.add_argument("--keyword", help="仅显示待办文本包含此关键词的结果")
    todo_map_command.add_argument(
        "--format",
        choices=("table", "json", "html", "markdown"),
        default="table",
        help="输出格式（默认：table）",
    )
    todo_map_command.add_argument(
        "--html",
        type=Path,
        help="同时生成离线 HTML 清单（默认：项目目录/.atlas/todo-map.html）",
    )
    todo_map_command.add_argument(
        "--markdown", type=Path, help="将当前筛选结果另存为 Markdown 待办清单"
    )

    todo_browser_command = commands.add_parser(
        "todo-browser", help="浏览 TODO、FIXME、HACK 注释并定位到源码"
    )
    todo_browser_command.add_argument("project", type=Path, help="源码项目目录")
    todo_browser_command.add_argument(
        "--marker",
        action="append",
        metavar="标记",
        help="追加自定义待办标记词，可重复指定",
    )
    todo_browser_command.add_argument(
        "--tag", action="append", metavar="标记", help="仅显示指定标记，可重复指定"
    )
    todo_browser_command.add_argument("--path", help="仅显示路径包含此文本的待办")
    todo_browser_command.add_argument(
        "--keyword", help="仅显示待办文本包含此关键词的结果"
    )
    todo_browser_command.add_argument(
        "--atlas",
        type=Path,
        help="复用 scan 生成的 Atlas 目录或 index.json（默认：重新建立索引）",
    )
    todo_browser_command.add_argument(
        "--format",
        choices=("table", "json", "html", "markdown"),
        default="table",
        help="输出格式（默认：table）",
    )
    todo_browser_command.add_argument(
        "--html",
        type=Path,
        help="同时生成离线 HTML 清单（默认：项目目录/.atlas/todo-browser.html）",
    )
    todo_browser_command.add_argument(
        "--markdown", type=Path, help="将当前筛选结果另存为 Markdown 待办清单"
    )

    dead_code_command = commands.add_parser(
        "dead-code-candidates", help="列出未发现项目内调用者的 Python 函数候选"
    )
    dead_code_command.add_argument(
        "project", type=Path, help="要扫描的 Python 项目目录"
    )
    dead_code_command.add_argument(
        "--html",
        type=Path,
        help="HTML 审阅清单路径（默认：项目目录/.atlas/dead-code-candidates.html）",
    )
    dead_code_command.add_argument(
        "--csv",
        type=Path,
        help="CSV 候选清单路径（默认：项目目录/.atlas/dead-code-candidates.csv）",
    )

    catalog_command = commands.add_parser(
        "api-catalog", help="生成 FastAPI 接口清单和 curl 请求示例"
    )
    catalog_command.add_argument(
        "--root", type=Path, required=True, help="FastAPI 项目目录"
    )
    catalog_command.add_argument(
        "--base-url", required=True, help="服务地址，例如 http://127.0.0.1:8000"
    )
    catalog_command.add_argument(
        "--html", type=Path, help="HTML 报告路径（默认：项目目录/api-catalog.html）"
    )

    database_map_command = commands.add_parser(
        "database-map", help="扫描静态声明的数据库模型和关系"
    )
    database_map_command.add_argument("project", type=Path, help="要扫描的项目目录")
    database_map_command.add_argument(
        "--format",
        choices=("json", "mermaid", "html"),
        default="json",
        help="输出格式（默认：json）",
    )
    database_map_command.add_argument(
        "--out", type=Path, help="将结果写入文件（默认输出到终端）"
    )

    diagram_command = commands.add_parser("diagram", help="从 Atlas 索引导出模块依赖图")
    diagram_command.add_argument("atlas", type=Path, help="scan 命令生成的 Atlas 目录")
    diagram_command.add_argument(
        "--package", action="append", help="包含此包及其子包，可重复指定"
    )
    diagram_command.add_argument(
        "--format",
        choices=("mermaid", "svg", "html"),
        default="html",
        help="导出格式（默认：html）",
    )
    diagram_command.add_argument("--out", type=Path, help="将图表写入指定文件")

    architecture_diagram_command = commands.add_parser(
        "architecture-diagram",
        help="从已有 Atlas 索引导出目录模块关系 Mermaid 图并标注循环依赖",
        description="从 scan 生成的索引导出可编辑的目录模块关系图。循环依赖会在节点和连线中标注。",
    )
    architecture_diagram_command.add_argument(
        "atlas", type=Path, help="scan 命令生成的 Atlas 目录或 index.json 文件"
    )
    architecture_diagram_command.add_argument(
        "--depth",
        type=int,
        default=1,
        help="每个目录节点保留的路径层级数（默认：1，至少为 1）",
    )
    architecture_diagram_command.add_argument(
        "--directory",
        default=".",
        help="仅显示此项目相对目录及其内部依赖（默认：项目根目录）",
    )
    architecture_diagram_command.add_argument(
        "--out",
        type=Path,
        help="Mermaid 输出路径（默认：索引目录/architecture-diagram.mmd）",
    )

    focused_map_command = commands.add_parser(
        "focused-map",
        help="从已有索引导出以单个模块为中心的静态依赖 Markdown 图",
        description=(
            "从已有 Atlas 索引导出聚焦 Mermaid 图及模块清单，不重新扫描源码。"
            "连线表示已解析的项目内静态依赖，不代表运行时调用事实。"
        ),
        chinese_errors=True,
    )
    focused_map_command.add_argument(
        "--atlas",
        type=Path,
        default=Path(".atlas"),
        metavar="索引路径",
        help="已有 Atlas 索引目录或 index.json 文件（默认：.atlas）",
    )
    focused_map_command.add_argument(
        "--module",
        required=True,
        metavar="模块",
        help="中心模块的精确模块 ID 或项目相对路径",
    )
    focused_map_command.add_argument(
        "--direction",
        choices=("dependencies", "dependents"),
        default="dependencies",
        help="展开方向：dependencies（依赖项）或 dependents（依赖方）；默认：dependencies",
    )
    focused_map_command.add_argument(
        "--depth",
        type=_nonnegative_int,
        default=1,
        metavar="层数",
        help="展开的静态依赖层数，必须为非负整数；0 仅显示中心模块（默认：1）",
    )
    focused_map_command.add_argument(
        "--out",
        type=Path,
        metavar="Markdown路径",
        help="Markdown 输出路径，自动创建父目录（默认输出到终端）",
    )

    graph_command = commands.add_parser(
        "graph", help="扫描 Python 和 Rust 仓库并生成可点击的模块依赖图"
    )
    graph_command.add_argument("--root", type=Path, required=True, help="仓库目录")
    graph_command.add_argument(
        "--json", type=Path, help="JSON 输出路径（默认：仓库/.atlas/module-graph.json）"
    )
    graph_command.add_argument(
        "--html",
        type=Path,
        help="离线 HTML 输出路径（默认：仓库/.atlas/module-graph.html）",
    )

    module_deps_command = commands.add_parser(
        "module-deps", help="查询指定模块的直接依赖并可导出 Mermaid 图"
    )
    module_deps_command.add_argument("project", type=Path, help="要扫描的项目目录")
    module_deps_command.add_argument(
        "module", help="模块 ID 或项目相对路径，例如 sample_store.checkout"
    )
    module_deps_command.add_argument(
        "--format",
        choices=("text", "mermaid"),
        default="text",
        help="输出格式（默认：text）",
    )
    module_deps_command.add_argument("--out", type=Path, help="输出文件路径")

    file_deps_command = commands.add_parser(
        "file-deps", help="查询指定文件的直接依赖和被依赖关系"
    )
    file_deps_command.add_argument("project", type=Path, help="要分析的项目目录")
    file_deps_command.add_argument("file", help="项目内文件的相对路径")

    module_route_command = commands.add_parser(
        "module-route",
        aliases=("module-dependency-route",),
        help="查询两个模块之间的静态依赖路径",
    )
    module_route_command.add_argument("project", type=Path, help="要分析的项目目录")
    module_route_command.add_argument("source", help="起始模块 ID 或项目相对路径")
    module_route_command.add_argument("target", help="目标模块 ID 或项目相对路径")
    module_route_command.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="输出格式（默认：text）",
    )
    module_route_command.add_argument("--out", type=Path, help="输出文件路径")

    module_cycles_command = commands.add_parser(
        "module-cycles",
        help="列出经过指定模块的实际闭合静态依赖循环",
        description=(
            "只列出经过所选模块并回到该模块的闭合循环；每条依赖边按解析方向展示，"
            "并附带可确认的源码位置。分析不会修改项目源码。"
        ),
        chinese_errors=True,
    )
    module_cycles_command.add_argument("project", type=Path, help="要分析的项目目录")
    module_cycles_command.add_argument(
        "module", help="模块 ID 或精确项目相对路径，例如 sample_store.checkout"
    )
    module_cycles_command.add_argument(
        "--limit",
        type=_positive_int,
        default=10,
        metavar="数量",
        help="最多列出的闭合循环数量（默认：10）",
    )
    module_cycles_command.add_argument(
        "--format",
        choices=("text", "markdown"),
        default="text",
        help="输出格式（默认：text）",
    )
    module_cycles_command.add_argument(
        "--out", type=Path, metavar="报告路径", help="将报告写入项目目录之外的文件"
    )

    module_impact_command = commands.add_parser(
        "module-impact", help="分析指定模块的依赖方及影响范围"
    )
    module_impact_command.add_argument("project", type=Path, help="要分析的项目目录")
    module_impact_command.add_argument(
        "module", help="模块 ID 或项目相对路径，例如 sample_store.checkout"
    )
    module_impact_command.add_argument(
        "--format",
        choices=("text", "markdown"),
        default="text",
        help="输出格式（默认：text）",
    )
    module_impact_command.add_argument("--out", type=Path, help="输出文件路径")

    module_risk_heatmap_command = commands.add_parser(
        "module-risk-heatmap",
        help="按 Git 历史分析模块风险热图",
        description="生成模块风险热图报告；可按指定日期范围统计 Git 变更。",
    )
    module_risk_heatmap_command.add_argument(
        "project", type=Path, help="本地 Git 项目目录"
    )
    module_risk_heatmap_command.add_argument(
        "--since", help="统计起始日期（YYYY-MM-DD，包含当天）"
    )
    module_risk_heatmap_command.add_argument(
        "--until", help="统计结束日期（YYYY-MM-DD，包含当天）"
    )
    module_risk_heatmap_command.add_argument(
        "--format",
        choices=("text", "markdown"),
        default="text",
        help="输出格式（默认：text）",
    )
    module_risk_heatmap_command.add_argument("--out", type=Path, help="输出文件路径")

    dependency_map_command = commands.add_parser(
        "dependency-map", help="扫描项目并生成 HTML 或 Mermaid 模块依赖图"
    )
    dependency_map_command.add_argument("project", type=Path, help="要扫描的项目目录")
    dependency_map_command.add_argument(
        "--format",
        choices=("html", "mermaid"),
        default="html",
        help="输出格式，默认为 html",
    )
    dependency_map_output = dependency_map_command.add_mutually_exclusive_group()
    dependency_map_output.add_argument(
        "--out",
        type=Path,
        help="输出文件路径，HTML 默认保存至项目目录/.atlas/dependency-map.html，Mermaid 默认输出到终端",
    )
    dependency_map_output.add_argument(
        "--html",
        type=Path,
        help="HTML 输出路径，兼容已有用法，仅适用于 --format html",
    )

    architecture_report_command = commands.add_parser(
        "architecture-report", help="生成项目技术栈与关键依赖概览"
    )
    architecture_report_command.add_argument(
        "project", type=Path, help="要分析的项目目录"
    )
    architecture_report_command.add_argument(
        "--html",
        type=Path,
        help="离线 HTML 输出路径（默认：项目目录/.atlas/architecture-report.html）",
    )

    repository_tour_command = commands.add_parser(
        "repository-tour", help="扫描项目并生成 Markdown 或 JSON 仓库导览"
    )
    repository_tour_command.add_argument("project", type=Path, help="要分析的项目目录")
    repository_tour_command.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="报告格式（默认：markdown）",
    )
    repository_tour_command.add_argument(
        "--output", type=Path, metavar="报告路径", help="将报告保存到指定路径"
    )

    module_guide_command = commands.add_parser(
        "module-guide", help="为项目生成 Markdown 或 JSON 模块导览"
    )
    module_guide_command.add_argument("project", type=Path, help="要分析的项目目录")
    module_guide_command.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="报告格式（默认：markdown）",
    )
    module_guide_command.add_argument(
        "--output", type=Path, metavar="报告路径", help="将报告保存到指定路径"
    )

    large_files_command = commands.add_parser(
        "large-files", help="按文件大小或源码行数生成可筛选报告"
    )
    large_files_command.add_argument("project", type=Path, help="要扫描的项目目录")
    large_files_command.add_argument(
        "--sort",
        choices=("size", "lines"),
        default="size",
        help="排序指标：size（文件大小）或 lines（源码行数；默认：size）",
    )
    large_files_command.add_argument(
        "--limit", type=int, default=20, help="最多显示的文件数（默认：20）"
    )
    large_files_command.add_argument(
        "--html",
        type=Path,
        help="离线 HTML 输出路径（默认：项目目录/.atlas/large-files.html）",
    )

    hotspots_command = commands.add_parser(
        "hotspots", help="按 Git 提交范围统计文件与模块变更热点"
    )
    hotspots_command.add_argument(
        "--repo", type=Path, default=Path("."), help="Git 仓库目录（默认：当前目录）"
    )
    hotspots_command.add_argument(
        "--range",
        dest="revision_range",
        required=True,
        help="Git 提交范围，例如 HEAD~20..HEAD",
    )
    hotspots_command.add_argument(
        "--html",
        type=Path,
        help="HTML 报告输出路径（默认：仓库/.atlas/change-hotspots.html）",
    )

    churn_command = commands.add_parser("churn", help="统计 Git 范围内变更最频繁的文件")
    churn_command.add_argument(
        "--repo", type=Path, default=Path("."), help="Git 仓库目录（默认：当前目录）"
    )
    churn_range = churn_command.add_mutually_exclusive_group(required=True)
    churn_range.add_argument(
        "--range",
        dest="revision_range",
        metavar="REVISION_RANGE",
        help="Git 提交范围，例如 HEAD~20..HEAD",
    )
    churn_range.add_argument(
        "--since", metavar="DATE", help="统计起始日期（YYYY-MM-DD，包含当天）"
    )
    churn_command.add_argument(
        "--until",
        metavar="DATE",
        help="统计截止日期（YYYY-MM-DD，包含当天；需与 --since 同用）",
    )
    churn_command.add_argument(
        "--limit", type=int, default=20, help="最多显示的文件数（默认：20）"
    )
    churn_command.add_argument("--output", type=Path, help="Markdown 报告输出路径")

    module_reference_command = commands.add_parser(
        "module-reference", help="为指定模块生成中文接口速查页"
    )
    module_reference_command.add_argument("project", type=Path, help="项目目录")
    module_reference_command.add_argument(
        "module", help="模块名，例如 mini_shop.catalog"
    )
    module_reference_command.add_argument(
        "--html",
        type=Path,
        help="HTML 输出路径（默认：项目目录/.atlas/module-reference/<模块名>.html）",
    )

    traceback_command = commands.add_parser(
        "traceback", help="将 Python 堆栈帧映射到本地源码", chinese_errors=True
    )
    traceback_command.add_argument(
        "stack_file", type=Path, metavar="堆栈文件", help="本地 traceback 文本文件"
    )
    traceback_command.add_argument(
        "--source-root",
        type=Path,
        required=True,
        metavar="目录",
        help="允许读取源码的根目录",
    )
    traceback_command.add_argument(
        "--format",
        choices=("terminal", "markdown"),
        default="terminal",
        help="输出格式：terminal（终端）或 markdown（默认：terminal）",
    )
    traceback_command.add_argument(
        "--output",
        type=Path,
        metavar="文件",
        help="将报告保存到新文件（不会覆盖已有文件；默认输出到终端）",
    )

    history_command = commands.add_parser(
        "history", help="查看文件、符号和提交的 Git 历史"
    )
    history_commands = history_command.add_subparsers(
        dest="history_command", required=True
    )
    file_history = history_commands.add_parser(
        "file",
        help="查看文件提交历史和变更差异（时间统一为 ISO-8601）",
        description="查看文件历史及差异；日期采用 ISO-8601 数字时区偏移，UTC 统一为 +00:00。",
    )
    file_history.add_argument("path", help="仓库内的相对文件路径")
    file_history.add_argument("--repo", type=Path, required=True, help="Git 仓库目录")
    file_history.add_argument("--start", type=int, help="仅查看源码行范围的历史")
    file_history.add_argument(
        "--end", type=int, help="行范围结束位置（需与 --start 同用）"
    )
    file_history.add_argument(
        "--limit", type=int, default=20, help="最多显示的提交数（默认：20）"
    )
    file_history.add_argument(
        "--commit",
        metavar="提交",
        help="查看指定提交对该文件的差异（可用提交哈希或引用）",
    )
    file_history.add_argument("--json", action="store_true", help="输出 JSON")
    file_history.add_argument("--html", type=Path, help="生成可离线打开的 HTML 历史页")
    symbol_history = history_commands.add_parser("symbol", help="查看影响符号的提交")
    symbol_history.add_argument("symbol")
    symbol_history.add_argument("--repo", type=Path, required=True)
    symbol_history.add_argument("--limit", type=int, default=20)
    symbol_history.add_argument("--json", action="store_true")
    commit_history = history_commands.add_parser("commit", help="查看提交及其变更文件")
    commit_history.add_argument("revision")
    commit_history.add_argument("--repo", type=Path, required=True)
    commit_history.add_argument("--json", action="store_true")
    blame_history = history_commands.add_parser("blame", help="查看文件中源码行的归属")
    blame_history.add_argument("path")
    blame_history.add_argument("--repo", type=Path, required=True)
    blame_history.add_argument("--line", type=int, required=True)
    blame_history.add_argument("--end-line", type=int)
    blame_history.add_argument("--json", action="store_true")
    view_history = history_commands.add_parser(
        "view", help="按文件或函数、类查看提交时间线并生成离线报告"
    )
    view_history.add_argument(
        "query", metavar="文件或符号", help="仓库相对文件路径或符号名"
    )
    view_history.add_argument("--repo", type=Path, required=True, help="Git 仓库目录")
    view_history.add_argument(
        "--atlas", type=Path, help="已生成的 Atlas 索引目录（默认：直接索引仓库）"
    )
    view_history.add_argument(
        "--kind",
        choices=("auto", "file", "symbol"),
        default="auto",
        help="查询类型（默认：自动识别）",
    )
    view_history.add_argument("--limit", type=int, default=20, help="最多显示的提交数")
    view_history.add_argument(
        "--format", choices=("text", "json"), default="text", help="终端输出格式"
    )
    view_history.add_argument("--html", type=Path, help="离线 HTML 报告输出路径")

    git_ownership_command = commands.add_parser(
        "git-ownership", help="按目录查看 Git 贡献者排行并生成离线报告"
    )
    git_ownership_command.add_argument("project", type=Path, help="本地 Git 项目目录")
    git_ownership_command.add_argument(
        "--since",
        required=True,
        help="统计起始日期（YYYY-MM-DD，包含当天，按运行环境本地时区解析）",
    )
    git_ownership_command.add_argument(
        "--until",
        required=True,
        help="统计截止日期（YYYY-MM-DD，包含当天，按运行环境本地时区解析）",
    )
    git_ownership_command.add_argument(
        "--directory",
        help="只统计仓库内该目录及其子目录（使用仓库相对路径）",
    )
    git_ownership_command.add_argument(
        "--html",
        type=Path,
        help="离线 HTML 报告路径（默认：项目目录/.atlas/git-ownership.html）",
    )

    review_command = commands.add_parser(
        "review", help="按下游影响评估变更符号的审查风险"
    )
    review_command.add_argument(
        "--repo", type=Path, required=True, help="要比较的 Git 仓库目录"
    )
    review_command.add_argument("--base", required=True, help="基准版本")
    review_command.add_argument("--head", required=True, help="目标版本")
    review_command.add_argument("--html", type=Path, help="生成可点击的 HTML 风险报告")
    review_command.add_argument("--markdown", type=Path, help="生成 Markdown 审查清单")

    api_diff_command = commands.add_parser(
        "api-diff", help="比较两个 Git 版本的公开函数、类及签名变化"
    )
    api_diff_command.add_argument(
        "base", metavar="基准版本", help="基准提交、分支或标签"
    )
    api_diff_command.add_argument(
        "head", metavar="目标版本", help="目标提交、分支或标签"
    )
    api_diff_command.add_argument(
        "--repo", type=Path, required=True, help="本地 Git 仓库目录"
    )
    api_diff_command.add_argument(
        "--format",
        choices=("markdown", "terminal", "json"),
        default="markdown",
        help="报告格式（markdown、terminal 或 json；默认：markdown）",
    )
    api_diff_command.add_argument(
        "--output", type=Path, help="报告保存路径（默认：输出到终端）"
    )

    signature_diff_command = commands.add_parser(
        "signature-diff", help="比较两个 Git 版本的 Python 函数和方法签名"
    )
    signature_diff_command.add_argument(
        "base", metavar="基准版本", help="基准提交、分支或标签"
    )
    signature_diff_command.add_argument(
        "head", metavar="目标版本", help="目标提交、分支或标签"
    )
    signature_diff_command.add_argument(
        "--repo", type=Path, required=True, help="本地 Git 仓库目录"
    )
    signature_diff_command.add_argument(
        "--path",
        action="append",
        default=[],
        metavar="路径",
        help="限定仓库内的文件或目录（可重复；相对路径）",
    )
    signature_diff_command.add_argument(
        "--format",
        choices=("terminal", "markdown", "json"),
        default="terminal",
        help="报告格式（terminal、markdown 或 json；默认：terminal）",
    )
    signature_diff_command.add_argument(
        "--output", type=Path, help="报告保存路径（默认：输出到终端）"
    )

    changed_symbols_command = commands.add_parser(
        "git-changed-symbols", help="定位 Git 差异中的变更行及所属符号"
    )
    changed_symbols_command.add_argument(
        "--base", required=True, metavar="基准版本", help="基准提交、分支或标签"
    )
    changed_symbols_command.add_argument(
        "--head", required=True, metavar="目标版本", help="目标提交、分支或标签"
    )
    changed_symbols_command.add_argument(
        "--repo", type=Path, required=True, metavar="仓库目录", help="本地 Git 仓库目录"
    )
    changed_symbols_command.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="输出格式（text 为文本，json 为 JSON；默认：text）",
    )
    changed_symbols_command.add_argument(
        "--output",
        type=Path,
        metavar="报告路径",
        help="报告保存路径（默认：输出到终端）",
    )

    change_impact_command = commands.add_parser(
        "change-impact", help="分析 Git 改动涉及的函数、直接调用者和模块"
    )
    change_impact_command.add_argument(
        "--repo", type=Path, required=True, help="Git 仓库目录"
    )
    change_source = change_impact_command.add_mutually_exclusive_group(required=True)
    change_source.add_argument(
        "--working-tree", action="store_true", help="比较 HEAD 与当前工作区"
    )
    change_source.add_argument("--base", help="基准提交、分支或标签；需同时指定 --head")
    change_impact_command.add_argument(
        "--head", help="目标提交、分支或标签（与 --base 配合使用）"
    )
    change_impact_command.add_argument(
        "--file",
        action="append",
        default=[],
        metavar="路径",
        help="只分析指定的差异文件，可重复指定",
    )
    change_impact_command.add_argument(
        "--html",
        type=Path,
        help="生成离线 HTML 报告（默认：仓库/.atlas/change-impact.html）",
    )

    module_change_impact_command = commands.add_parser(
        "change-module-impact",
        aliases=("compare-ref-impact",),
        help="根据变更文件分析受影响模块",
        description="使用已有 Atlas 索引分析 Git 改动或指定文件影响的模块。",
    )
    module_change_impact_command.add_argument(
        "--repo", type=Path, required=True, metavar="仓库目录", help="本地仓库目录"
    )
    module_change_impact_command.add_argument(
        "--file",
        action="append",
        default=[],
        metavar="路径",
        help="指定变更文件，可重复指定；与 --working-tree、--base/--head 互斥",
    )
    module_change_impact_command.add_argument(
        "--working-tree", action="store_true", help="比较 HEAD 与当前工作区"
    )
    module_change_impact_command.add_argument(
        "--base", metavar="基准版本", help="比较范围的起始提交、分支或标签"
    )
    module_change_impact_command.add_argument(
        "--head",
        metavar="目标版本",
        help="比较范围的目标提交、分支或标签（需同时指定 --base）",
    )
    module_change_impact_command.add_argument(
        "--atlas",
        type=Path,
        help="已有 Atlas 目录或 index.json 文件（默认：仓库/.atlas）",
    )
    module_change_impact_command.add_argument(
        "--format",
        choices=("text", "markdown", "json"),
        default="text",
        help="报告格式（text、markdown 或 json；默认：text）",
    )
    module_change_impact_command.add_argument(
        "--out", type=Path, metavar="报告路径", help="将报告写入指定路径"
    )

    change_impact_query_command = commands.add_parser(
        "change-impact-query",
        help="按文件、符号或工作区改动查询直接调用方和受影响模块",
        description="使用现有 Atlas 索引查询文件、符号或工作区改动的直接调用方和影响模块。",
        chinese_errors=True,
    )
    change_impact_query_command.add_argument(
        "--repo", type=Path, required=True, metavar="仓库目录", help="本地项目目录"
    )
    impact_query = change_impact_query_command.add_mutually_exclusive_group(
        required=True
    )
    impact_query.add_argument(
        "--file",
        action="append",
        default=[],
        metavar="路径",
        help="项目内文件路径，可重复指定",
    )
    impact_query.add_argument("--symbol", metavar="符号", help="符号名称或限定名")
    impact_query.add_argument(
        "--working-tree", action="store_true", help="查询工作区已跟踪文件改动的影响"
    )
    change_impact_query_command.add_argument(
        "--atlas",
        type=Path,
        help="已有 Atlas 索引目录或 index.json（默认：仓库/.atlas；不会重新索引）",
    )
    change_impact_query_command.add_argument(
        "--format",
        choices=("text", "json", "markdown"),
        default="text",
        help="标准输出格式（text、json 或 markdown；默认：text）",
    )
    change_impact_query_command.add_argument(
        "--markdown", type=Path, metavar="报告路径", help="同时导出 Markdown 报告"
    )

    change_review_map_command = commands.add_parser(
        "change-review-map",
        help="按文件差异、变更符号和直接调用者生成审查地图",
        description="比较基准版本与当前工作区，汇总文件差异、源码证据和直接影响位置。",
    )
    change_review_map_command.add_argument(
        "--repo", type=Path, required=True, help="本地 Git 仓库目录"
    )
    change_review_map_command.add_argument(
        "--base",
        default="HEAD",
        metavar="基准版本",
        help="与当前工作区比较的提交、分支或标签（默认：HEAD）",
    )
    change_review_map_command.add_argument(
        "--file",
        action="append",
        default=[],
        metavar="路径",
        help="只分析指定的变更文件，可重复指定",
    )
    change_review_map_command.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="输出格式（默认：markdown）",
    )
    change_review_map_command.add_argument(
        "--output", type=Path, metavar="报告路径", help="将报告保存到仓库外的文件"
    )

    changed_files_test_map_command = commands.add_parser(
        "changed-files-test-map",
        help="为 Git 变更文件映射相关测试",
        description="分析工作区或提交范围内的变更文件，并查找相关测试。",
    )
    changed_files_test_map_command.add_argument(
        "--repo",
        type=Path,
        required=True,
        metavar="仓库目录",
        help="本地 Git 仓库目录",
    )
    changed_files_test_map_command.add_argument(
        "--working-tree", action="store_true", help="比较 HEAD 与当前工作区"
    )
    changed_files_test_map_command.add_argument(
        "--base", metavar="基准版本", help="比较范围的起始提交、分支或标签"
    )
    changed_files_test_map_command.add_argument(
        "--head",
        metavar="目标版本",
        help="比较范围的目标提交、分支或标签（需同时指定 --base）",
    )
    changed_files_test_map_command.add_argument(
        "--file",
        action="append",
        default=[],
        metavar="路径",
        help="只分析指定的变更文件，可重复指定",
    )
    changed_files_test_map_command.add_argument(
        "--markdown",
        type=Path,
        metavar="报告路径",
        help="将 Markdown 报告写入指定路径",
    )

    revision_dependency_diff_command = commands.add_parser(
        "revision-dependency-diff",
        help="比较两个 Git 版本之间的依赖边变化",
        description=(
            "比较两个本地 Git 版本中静态识别到的模块依赖边，列出新增和移除关系。"
            "目前支持 Python、Rust；动态导入等运行时关系无法完整识别，未支持语言、"
            "解析失败或索引范围外的文件会列为未分析。与 change-module-impact 不同，"
            "本命令比较依赖边本身，不查询变更文件的影响范围。"
        ),
        chinese_errors=True,
    )
    revision_dependency_diff_command.add_argument(
        "--repo", type=Path, required=True, metavar="仓库目录", help="本地 Git 仓库目录"
    )
    revision_dependency_diff_command.add_argument(
        "--base",
        required=True,
        metavar="基准版本",
        help="比较范围的起始提交、分支或标签",
    )
    revision_dependency_diff_command.add_argument(
        "--head",
        required=True,
        metavar="目标版本",
        help="比较范围的目标提交、分支或标签",
    )
    revision_dependency_diff_command.add_argument(
        "--format",
        choices=("text", "markdown"),
        default="text",
        help="输出格式（text 或 markdown；默认：text）",
    )
    revision_dependency_diff_command.add_argument(
        "--out",
        type=Path,
        metavar="报告路径",
        help="将报告写入指定路径（默认输出到终端）",
    )

    working_tree_impact_command = commands.add_parser(
        "working-tree-impact",
        help="分析暂存快照模块引用或已有索引的改动影响",
        description=(
            "staged 默认比较 HEAD 与 Git index，生成变更文件及其直接引用模块的审查导航。"
            "显式指定 --atlas 时使用已有索引分析符号影响。"
            "unstaged 使用已有索引分析 Git index 与工作区差异。"
        ),
        chinese_errors=True,
    )
    working_tree_impact_command.add_argument(
        "--repo",
        type=Path,
        required=True,
        metavar="仓库目录",
        help="本地 Git 仓库目录",
    )
    working_tree_impact_command.add_argument(
        "--scope",
        choices=("staged", "unstaged"),
        required=True,
        metavar="范围",
        help="选择 staged（HEAD → Git index）或 unstaged（Git index → 工作区）",
    )
    working_tree_impact_command.add_argument(
        "--atlas",
        type=Path,
        metavar="索引路径",
        help=(
            "已有 Atlas 目录或 index.json。staged 显式指定时分析符号影响，"
            "unstaged 默认使用仓库/.atlas"
        ),
    )
    working_tree_impact_command.add_argument(
        "--output",
        type=Path,
        metavar="报告路径",
        help="同时导出 Markdown 检查清单，目标路径须位于仓库、Git 元数据和 Atlas 索引目录外",
    )

    impact_command = commands.add_parser(
        "impact",
        help="查看符号影响，或比较两个 Git 提交的模块影响",
        description=(
            "符号查询：impact 符号 [--root 仓库目录]，兼容 impact 项目目录 --symbol 符号。"
            "提交比较：impact [仓库目录] --base 基准版本 [--head 目标版本]，"
            "或 impact --root 仓库目录 --base 基准版本。目标版本默认为 HEAD；"
            "仅扫描目标提交，不读取或写入 Atlas 索引，不切换工作区，不联网。"
        ),
    )
    impact_command.add_argument(
        "target",
        nargs="?",
        metavar="符号或仓库目录",
        help="符号名称、旧格式项目目录，或 --base 提交比较模式的仓库目录（默认：当前目录）",
    )
    impact_command.add_argument(
        "--root",
        type=Path,
        help="仓库目录（默认：当前 Git 仓库根目录，非 Git 目录使用当前目录）",
    )
    impact_command.add_argument(
        "--base", metavar="基准版本", help="比较模块影响的基准提交、分支或标签"
    )
    impact_command.add_argument(
        "--head",
        metavar="目标版本",
        help="比较模块影响的目标提交、分支或标签（需指定 --base；默认：HEAD）",
    )
    impact_command.add_argument(
        "--symbol",
        help="符号名、限定名、ID 或路由路径（旧格式项目优先命令）",
    )
    impact_command.add_argument(
        "--depth",
        type=int,
        help="依赖追踪的最大深度（默认：1）",
    )
    impact_command.add_argument(
        "--direction",
        choices=("incoming", "outgoing", "both"),
        help="追踪调用者、被调用函数或两者",
    )
    impact_command.add_argument("--package", help="按包或模块前缀筛选关联符号")
    impact_command.add_argument("--file-type", help="按文件扩展名筛选，例如 py")
    impact_command.add_argument(
        "--kind",
        help="按类型筛选关联符号：class、function、config 或 route",
    )
    impact_command.add_argument(
        "--changed",
        choices=("changed", "unchanged"),
        help="按工作区相对于索引 Git 版本的变化状态筛选",
    )
    impact_command.add_argument(
        "--scope",
        choices=("all", "production", "tests"),
        help="显示所有受影响代码、生产代码或测试（默认：all）",
    )
    impact_command.add_argument(
        "--format",
        choices=("terminal", "text", "markdown", "json", "html"),
        help="报告格式（提交比较默认 text，符号查询默认终端，旧格式默认 Markdown）",
    )
    impact_format = impact_command.add_mutually_exclusive_group()
    impact_format.add_argument(
        "--json", dest="format", action="store_const", const="json", help="输出 JSON"
    )
    impact_format.add_argument(
        "--markdown",
        dest="format",
        action="store_const",
        const="markdown",
        help="输出 Markdown",
    )
    impact_command.add_argument("--output", type=Path, help="将报告写入文件")
    impact_command.add_argument("--html", type=Path, help="生成可点击的 HTML 影响报告")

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

    symbol_impact_command = commands.add_parser(
        "symbol-impact", help="分析已索引符号的调用者、被调用函数和未解析调用"
    )
    symbol_impact_command.add_argument("project", type=Path, help="项目目录")
    symbol_impact_command.add_argument(
        "--atlas",
        type=Path,
        help="已有 Atlas 索引目录或 index.json（默认：项目/.atlas；不会重新索引）",
    )
    symbol_impact_command.add_argument(
        "--symbol", required=True, help="函数或方法名称、限定名或符号 ID"
    )
    symbol_impact_command.add_argument(
        "--depth", type=int, default=1, help="调用关系展开层数（默认：1）"
    )
    symbol_impact_command.add_argument(
        "--markdown", type=Path, help="将 Markdown 报告写入指定文件；文本仍输出到终端"
    )

    call_path_command = commands.add_parser(
        "symbol-call-path",
        help="查找两个 Python 函数之间的静态调用路径",
        description="查找起点函数到终点函数之间的静态调用路径，可通过符号名或文件位置指定端点。",
    )
    call_path_command.add_argument(
        "project", type=Path, help="要检查的 Python 项目目录"
    )
    call_path_command.add_argument(
        "--atlas",
        type=Path,
        help="已有 Atlas 目录或 index.json 文件（省略时直接索引项目）",
    )
    from_query = call_path_command.add_mutually_exclusive_group(required=True)
    from_query.add_argument("--from-symbol", help="起点函数名、限定名或符号 ID")
    from_query.add_argument(
        "--from-file", help="项目内起点 Python 文件路径；需同时指定 --from-line"
    )
    call_path_command.add_argument(
        "--from-line", type=int, help="起点文件中的行号，用于选择函数"
    )
    to_query = call_path_command.add_mutually_exclusive_group(required=True)
    to_query.add_argument("--to-symbol", help="终点函数名、限定名或符号 ID")
    to_query.add_argument(
        "--to-file", help="项目内终点 Python 文件路径；需同时指定 --to-line"
    )
    call_path_command.add_argument(
        "--to-line", type=int, help="终点文件中的行号，用于选择函数"
    )
    call_path_command.add_argument(
        "--max-depth", type=int, default=8, help="单条路径最多包含的调用边数（默认：8）"
    )
    call_path_command.add_argument(
        "--max-paths", type=int, default=20, help="最多返回的路径数（默认：20）"
    )
    call_path_command.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="输出格式（默认：text）",
    )
    call_path_command.add_argument("--out", type=Path, help="将结果写入指定文件")

    callers_command = commands.add_parser(
        "callers",
        help="查找 Python 函数的调用者并展开上游调用链",
        description="按符号或文件位置查找 Python 函数的调用者，并生成可点击回到源码的离线 HTML 报告。",
    )
    callers_command.add_argument("project", type=Path, help="要检查的 Python 项目目录")
    callers_command.add_argument(
        "--atlas",
        type=Path,
        help="已生成 Atlas 索引的目录或 index.json 文件",
    )
    callers_query = callers_command.add_mutually_exclusive_group(required=True)
    callers_query.add_argument("--symbol", help="函数限定名或符号 ID")
    callers_query.add_argument(
        "--file", help="项目内 Python 文件路径；需同时指定 --line"
    )
    callers_command.add_argument(
        "--line", type=int, help="文件中的行号，用于按位置选择目标函数"
    )
    callers_command.add_argument(
        "--depth",
        type=int,
        default=2,
        help="从目标开始最多追踪的调用边数（默认：2）",
    )
    callers_command.add_argument(
        "--html", type=Path, help="额外生成可点击调用点的离线 HTML 报告"
    )

    direct_callers_command = commands.add_parser(
        "direct-callers",
        help="查找 Python 函数的直接调用者",
        description=(
            "查找 Python 函数的直接调用者，按模块名和顶层函数名查找可静态确认的调用位置。"
            "动态属性调用、星号导入等形式可能无法识别，零结果不代表无人调用。"
        ),
    )
    direct_callers_command.add_argument(
        "project", type=Path, help="要检查的 Python 项目目录"
    )
    direct_callers_command.add_argument(
        "--symbol",
        required=True,
        help="目标模块中的顶层函数名，格式为 模块名.函数名",
    )
    direct_callers_command.add_argument(
        "--atlas",
        type=Path,
        help="已生成 Atlas 索引的目录或 index.json 文件",
    )

    serve_command = commands.add_parser("serve", help="在浏览器中查看生成的 Atlas 索引")
    serve_command.add_argument("atlas", type=Path, help="由 scan 命令生成的目录")
    serve_command.add_argument(
        "--host", default="127.0.0.1", help="监听地址（默认：127.0.0.1）"
    )
    serve_command.add_argument(
        "--port", type=int, default=8000, help="监听端口（默认：8000）"
    )
    return parser


def _resolve_tour_path(project: Path, reference: str) -> Path:
    """Resolve a route name in reading_tours or a project-relative JSON path."""
    root = project.expanduser().resolve()
    for item in list_tours(root):
        path = Path(item["path"]).expanduser().resolve()
        if reference == item["name"] or reference == path.stem:
            return path

    candidate = Path(reference).expanduser()
    if candidate.is_absolute():
        return candidate.resolve()
    if candidate.suffix.lower() == ".json" or candidate.parent != Path("."):
        return (root / candidate).resolve()
    return (root / "reading_tours" / f"{reference}.json").resolve()


def _validate_module_change_files(
    repo: Path, files: list[str], index: dict[str, object]
) -> list[str]:
    """Validate explicit module-impact paths and return repository paths.

    Atlas stores source locations relative to the scanned repository.  Normalize
    explicit paths to that representation while accepting indexed module IDs and
    deleted indexed paths.  Reject paths which escape the repository or do not
    point to regular files.
    """
    if not repo.is_dir():
        raise ValueError(f"仓库目录不存在：{repo}")

    graph = build_graph(index)
    indexed_module_ids = {
        str(node["id"])
        for node in graph.get("nodes", [])
        if isinstance(node, dict) and node.get("id") is not None
    }
    indexed_paths = {
        posixpath.normpath(str(node["path"]).replace("\\", "/"))
        for node in graph.get("nodes", [])
        if isinstance(node, dict) and node.get("path") is not None
    }

    validated: list[str] = []
    for value in files:
        original = str(value)
        # Git and Atlas use POSIX separators even when callers provide a
        # Windows-style path.  Normalizing before constructing Path also keeps
        # those paths usable on Unix hosts.
        normalized_value = posixpath.normpath(original.replace("\\", "/"))
        if normalized_value in indexed_module_ids:
            validated.append(normalized_value)
            continue

        candidate = Path(original.replace("\\", "/")).expanduser()
        resolved = (
            candidate if candidate.is_absolute() else repo / candidate
        ).resolve()
        try:
            relative = resolved.relative_to(repo)
        except ValueError as error:
            raise ValueError(
                f"文件路径必须位于仓库内：{original}（仓库：{repo}）"
            ) from error
        normalized_relative = posixpath.normpath(relative.as_posix())
        if not resolved.exists():
            if normalized_relative in indexed_paths:
                validated.append(normalized_relative)
                continue
            raise ValueError(f"文件不存在：{original}（仓库：{repo}）")
        if not resolved.is_file():
            raise ValueError(f"指定路径不是文件：{original}（仓库：{repo}）")
        validated.append(normalized_relative)
    return validated


def _tour_step_id(tour: dict[str, object], number: int) -> str:
    steps = tour.get("steps")
    if not isinstance(steps, list) or number < 1 or number > len(steps):
        count = len(steps) if isinstance(steps, list) else 0
        raise ValueError(f"步骤序号应在 1 到 {count} 之间")
    step = steps[number - 1]
    if not isinstance(step, dict) or not isinstance(step.get("id"), str):
        raise TypeError(f"第 {number} 步缺少有效的步骤编号")
    return step["id"]


def _print_tour_steps(tour: dict[str, object]) -> None:
    steps = tour.get("steps", [])
    print(f"路线：{tour.get('name', '未命名')}（{len(steps)} 步）")
    for number, step in enumerate(steps, start=1):
        source = step.get("source", {})
        path = source.get("path", "未知文件")
        start = source.get("start_line", "?")
        end = source.get("end_line", start)
        location = f"{path}:{start}" if start == end else f"{path}:{start}-{end}"
        print(
            f"{number}. [{step.get('id', '未知编号')}] {step.get('title', '未命名步骤')} — {location}"
        )
        print(f"   {step.get('explanation', '')}")


def _render_symbol_search_result(result: dict[str, object]) -> str:
    line = int(result["line"])
    lines = [f"{result['type']}  {result['qualname']}  {result['path']}:{line}"]
    source = str(result.get("source") or "")
    if not source:
        lines.append("  （索引未包含可显示的源码片段）")
        return "\n".join(lines)

    source_lines = source.splitlines()
    excerpt = source_lines[:12]
    width = len(str(line + len(excerpt) - 1))
    lines.extend(
        f"  {number:>{width}} | {source_line}"
        for number, source_line in enumerate(excerpt, start=line)
    )
    if len(source_lines) > len(excerpt):
        lines.append("  …（源码片段已截断）")
    return "\n".join(lines)


def _render_symbol_search_context_result(result: dict[str, object]) -> str:
    line = int(result["line"])
    lines = [f"{result['type']}  {result['qualname']}  {result['path']}:{line}"]
    lines.append(f"  语言：{result.get('language') or '未知'}")
    related = result.get("related_symbols") or []
    related_names = [
        str(symbol.get("qualname") or symbol.get("name") or symbol.get("id"))
        for symbol in related
    ]
    lines.append(f"  相关符号：{'、'.join(related_names) if related_names else '无'}")
    source = str(result.get("snippet") or result.get("source") or "")
    if not source:
        lines.append("  （索引未包含可显示的源码片段）")
        return "\n".join(lines)

    source_start = int(result.get("source_line") or line)
    source_lines = source.splitlines()
    width = len(str(source_start + len(source_lines) - 1))
    lines.extend(
        f"  {number:>{width}} | {source_line}"
        for number, source_line in enumerate(source_lines, start=source_start)
    )
    return "\n".join(lines)


def _render_file_history_text(report: dict[str, object]) -> str:
    path = str(report.get("path") or report.get("query") or "")
    lines = [f"文件历史：{path}"]
    if not report.get("available"):
        lines.append(str(report.get("reason") or "无法读取 Git 历史。"))
        return "\n".join(lines) + "\n"

    commits = report.get("commits") or []
    lines.append(f"提交数：{len(commits)}")

    def file_names(value: object) -> list[str]:
        if not isinstance(value, list):
            return [path] if path else []
        names = [
            str(item.get("path")) if isinstance(item, dict) else str(item)
            for item in value
        ]
        return names or ([path] if path else [])

    for commit in commits:
        lines.append(
            f"\n{commit.get('date', '')}  {commit.get('author', '未知作者')}  "
            f"{commit.get('short_hash', '')}"
        )
        lines.append(f"  {commit.get('subject', '')}")
        lines.append(f"  变更文件：{', '.join(file_names(commit.get('files')))}")
        lines.append(
            f"  差异摘要：新增 {commit.get('additions', 0)} 行，"
            f"删除 {commit.get('deletions', 0)} 行"
        )
    if not commits:
        lines.append("没有找到相关提交。")

    selected = report.get("selected_commit")
    if isinstance(selected, dict) and selected.get("available") is not False:
        lines.append(
            f"\n指定提交差异：{selected.get('short_hash', '')} "
            f"{selected.get('subject', '')}"
        )
        lines.append(
            f"作者：{selected.get('author', '未知作者')}  "
            f"日期：{selected.get('date', '')}"
        )
        lines.append(f"变更文件：{', '.join(file_names(selected.get('files')))}")
        lines.append(
            f"差异摘要：新增 {selected.get('additions', 0)} 行，"
            f"删除 {selected.get('deletions', 0)} 行"
        )
        patch = str(selected.get("patch") or "")
        lines.append(patch.rstrip() if patch else "该提交没有可显示的文本差异。")
    elif isinstance(selected, dict):
        lines.append(
            f"\n无法查看指定提交差异：{selected.get('reason', '无法读取指定提交。')}"
        )
    return "\n".join(lines) + "\n"


def _file_churn_entries(report: dict[str, object]) -> list[dict[str, object]]:
    files = report.get("files")
    if not isinstance(files, list):
        return []
    return [item for item in files if isinstance(item, dict)]


def _render_file_churn_text(report: dict[str, object]) -> str:
    lines = ["文件变更热点"]
    scope = report.get("scope")
    if scope:
        lines.append(f"统计范围：{scope}")
    if not report.get("available"):
        lines.append(str(report.get("reason") or "无法读取 Git 变更历史。"))
        return "\n".join(lines) + "\n"

    files = _file_churn_entries(report)
    lines.append(f"文件数：{len(files)}")
    for entry in files:
        lines.append(
            f"{entry.get('path', '未知文件')}：{entry.get('changes', 0)} 次变更"
        )
    if not files:
        lines.append("该范围内没有文件变更。")
    return "\n".join(lines) + "\n"


def _render_file_churn_markdown(report: dict[str, object]) -> str:
    lines = ["# 文件变更热点", ""]
    scope = report.get("scope")
    if scope:
        lines.extend([f"统计范围：`{scope}`", ""])
    if not report.get("available"):
        lines.append(str(report.get("reason") or "无法读取 Git 变更历史。"))
        return "\n".join(lines) + "\n"

    files = _file_churn_entries(report)
    lines.extend([f"文件数：{len(files)}", ""])
    if files:
        lines.extend(["| 文件 | 变更次数 |", "| --- | ---: |"])
        for entry in files:
            path = str(entry.get("path", "未知文件")).replace("|", "\\|")
            lines.append(f"| `{path}` | {entry.get('changes', 0)} |")
    else:
        lines.append("该范围内没有文件变更。")
    return "\n".join(lines) + "\n"


def _write_change_review_map(repo: Path, output: Path, content: str) -> Path:
    repo = repo.expanduser().resolve()
    output = output.expanduser()
    try:
        target = output.resolve()
        parent = output.parent.resolve()
    except RuntimeError as error:
        raise ValueError(f"无法解析报告路径：{output}") from error

    protected = [repo]
    for option in ("--absolute-git-dir", "--git-common-dir"):
        result = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", option],
            capture_output=True,
            check=False,
        )
        if result.returncode:
            detail = os.fsdecode(result.stderr).strip()
            raise ValueError(f"无法确定 Git 元数据目录：{detail or repo}")
        path = repo / os.fsdecode(result.stdout.removesuffix(b"\n"))
        protected.append(path.resolve())

    candidates = (Path(os.path.abspath(output)), parent / output.name, target)
    if any(path.is_relative_to(root) for path in candidates for root in protected):
        raise ValueError("报告路径必须位于被分析仓库和 Git 元数据目录之外。")
    if target.exists() and not target.is_file():
        raise ValueError(f"报告路径必须指向普通文件：{target}")

    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=target.parent, delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write(content)
        temporary.replace(target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return target


def _write_working_tree_impact_checklist(
    repo: Path, index_path: Path | None, output: Path, content: str
) -> Path:
    repo = repo.expanduser().resolve()
    output = output.expanduser()
    protected = [repo]
    try:
        if index_path is not None:
            atlas_path = index_path.expanduser().resolve()
            atlas_directory = (
                atlas_path.parent
                if not atlas_path.is_dir() and atlas_path.suffix.lower() == ".json"
                else atlas_path
            )
            protected.append(atlas_directory)
        target = output.resolve()
        parent = output.parent.resolve()
    except RuntimeError as error:
        raise ValueError(f"无法解析检查清单路径：{output}") from error

    for option in ("--absolute-git-dir", "--git-common-dir"):
        result = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", option],
            capture_output=True,
            check=False,
        )
        if result.returncode:
            detail = os.fsdecode(result.stderr).strip()
            raise ValueError(f"无法确定 Git 元数据目录：{detail or repo}")
        path = repo / os.fsdecode(result.stdout.removesuffix(b"\n"))
        protected.append(path.resolve())

    candidates = (Path(os.path.abspath(output)), parent / output.name, target)
    if any(path.is_relative_to(root) for path in candidates for root in protected):
        raise ValueError("检查清单必须写在仓库、Git 元数据和 Atlas 索引目录之外。")
    if target.exists() and not target.is_file():
        raise ValueError(f"检查清单路径必须指向普通文件：{target}")
    if index_path is not None:
        _read_atlas_index(index_path)

    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=target.parent, delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write(content)
        temporary.replace(target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return target


def _write_symbol_context_pack(index_path: Path, output: Path, content: str) -> Path:
    atlas_index, atlas_directory, index = _read_atlas_index(index_path)
    source_root = index.get("source_root")
    root_file = atlas_directory / "source_root.txt"
    if not source_root and root_file.is_file():
        source_root = root_file.read_text(encoding="utf-8").strip()
    if not isinstance(source_root, str) or not source_root:
        raise ValueError("索引缺少源码根目录，无法安全写入上下文包。")

    try:
        root = (atlas_directory / source_root).resolve()
        target = output.expanduser().resolve()
        protected = [atlas_index.resolve(), root_file.resolve()]
        protected.extend(
            (root / module["path"]).resolve()
            for module in index["modules"]
            if isinstance(module, dict) and isinstance(module.get("path"), str)
        )
    except RuntimeError as error:
        raise ValueError(f"无法解析上下文包输出或源码路径：{output}") from error
    for source in protected:
        if target == source or (
            target.exists() and source.exists() and target.samefile(source)
        ):
            raise ValueError(f"上下文包输出不能覆盖已索引源码或索引文件：{output}")
    if target.exists() and not target.is_file():
        raise ValueError(f"上下文包输出必须指向普通文件：{output}")

    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=target.parent, delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write(content)
        temporary.replace(target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    arguments = sys.argv[1:] if argv is None else argv
    if arguments and arguments[0] in {
        "change-impact-query",
        "file-deps",
        "focused-map",
        "revision-dependency-diff",
        "module-cycles",
        "traceback",
        "working-tree-impact",
    }:
        parser.chinese_errors = True
    args = parser.parse_args(arguments)
    try:
        if args.command == "scan":
            data = scan(args.project, args.out)
            print(
                f"已索引 {len(data['modules'])} 个模块和 {len(data['symbols'])} 个符号，"
                f"索引位置：{args.out}"
            )
            return 0
        if args.command == "traceback":
            report = analyze_traceback_source(args.stack_file, args.source_root)
            content = (
                render_traceback_markdown(report)
                if args.format == "markdown"
                else render_traceback_terminal(report)
            )
            if args.output is None:
                print(content, end="")
            else:
                output = args.output.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with output.open("x", encoding="utf-8") as handle:
                        handle.write(content)
                except FileExistsError as error:
                    raise ValueError(
                        f"报告文件已存在，为避免覆盖堆栈或源码，未写入：{output}"
                    ) from error
                print(f"已生成 traceback 源码导航报告：{output}")
            return 0
        if args.command == "incremental-index":
            data = incremental_index(
                args.project, args.atlas, force=args.force, paths=args.paths
            )
            summary = data.get("incremental", data)
            if args.format == "json":
                print(
                    json.dumps(
                        {
                            "schema": "codebase-atlas.incremental-index.v1",
                            "data": summary,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return 0
            print(
                "增量索引已更新："
                f"更新 {summary.get('updated', 0)}，"
                f"跳过 {summary.get('skipped', 0)}，"
                f"失败 {summary.get('failed', 0)}，"
                f"删除 {summary.get('deleted', 0)}"
            )
            status_labels = {
                "added": "新增",
                "modified": "修改",
                "deleted": "删除",
                "failed": "失败",
            }
            for item in summary.get("changed_file_details", []):
                if isinstance(item, dict):
                    status = status_labels.get(
                        str(item.get("status", "modified")),
                        str(item.get("status", "修改")),
                    )
                    print(f"{status} {item.get('path', '')}")
                else:
                    print(str(item))
            return 0
        if args.command == "affected":
            report = analyze_affected(args.project, atlas=args.atlas)
            if args.format == "json":
                print(render_affected_json(report), end="")
            else:
                print(render_affected_terminal(report), end="")
            return 0
        if args.command == "module-overview":
            atlas_path = args.atlas.expanduser().resolve()
            index_path = (
                atlas_path
                if atlas_path.is_file() or atlas_path.name == "index.json"
                else atlas_path / "index.json"
            )
            if not index_path.is_file():
                output_path = (
                    index_path.parent if index_path.name == "index.json" else atlas_path
                )
                scan_command = shlex.join(
                    ["atlas", "scan", "PROJECT", "--out", str(output_path)]
                )
                overview_command = shlex.join(
                    ["atlas", "module-overview", "--atlas", str(atlas_path)]
                )
                raise ValueError(
                    f"索引文件不存在：{index_path}；请先运行 `{scan_command}`，"
                    f"再运行 `{overview_command}`。"
                )
            index = json.loads(index_path.read_text(encoding="utf-8"))
            report = analyze_module_overview(index)
            if args.output is not None:
                output = args.output.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(
                    render_module_overview_markdown(report), encoding="utf-8"
                )
                print(f"已导出模块概览：{output}")
            else:
                print(render_module_overview_terminal(report), end="")
            return 0
        if args.command == "search":
            atlas_path = args.atlas.expanduser().resolve()
            index_path = (
                atlas_path
                if atlas_path.is_file() or atlas_path.name == "index.json"
                else atlas_path / "index.json"
            )
            if not index_path.is_file():
                raise ValueError(f"索引文件不存在：{index_path}；请先运行 atlas scan。")
            index = json.loads(index_path.read_text(encoding="utf-8"))
            extended = (
                args.mode == "text"
                or args.path is not None
                or args.language is not None
                or args.context is not None
                or args.format == "html"
            )
            context = 3 if extended and args.context is None else args.context
            results = search_symbols(
                index,
                args.query,
                kind=args.kind,
                limit=args.limit,
                mode=args.mode,
                path=args.path,
                language=args.language,
                context=context,
            )
            if extended:
                report = {
                    "query": args.query,
                    "kind": args.kind,
                    "mode": args.mode,
                    "path": args.path,
                    "language": args.language,
                    "context": context,
                    "results": results,
                }
                if args.format == "json":
                    rendered = render_symbol_search_json(report)
                elif args.format == "html":
                    source_root = index.get("source_root")
                    rendered = render_symbol_search_html(
                        report,
                        source_root=(
                            index_path.parent / source_root if source_root else None
                        ),
                    )
                elif not results:
                    rendered = f"没有找到与“{args.query}”匹配的符号或文件。\n"
                else:
                    rendered = (
                        "\n".join(
                            _render_symbol_search_context_result(result)
                            for result in results
                        )
                        + "\n"
                    )
            elif args.format == "json":
                result_fields = (
                    "id",
                    "name",
                    "qualname",
                    "kind",
                    "type",
                    "path",
                    "line",
                    "source",
                    "score",
                )
                report = {
                    "schema": "codebase-atlas.symbol-search.v1",
                    "data": {
                        "query": args.query,
                        "kind": args.kind,
                        "results": [
                            {field: result.get(field) for field in result_fields}
                            for result in results
                        ],
                    },
                }
                rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
            elif not results:
                rendered = f"没有找到与“{args.query}”匹配的符号或文件。\n"
            else:
                rendered = (
                    "\n".join(
                        _render_symbol_search_result(result) for result in results
                    )
                    + "\n"
                )

            if args.output is not None:
                output = args.output.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(rendered, encoding="utf-8")
                print(f"已保存搜索结果：{output}")
            else:
                print(rendered, end="")
            return 0
        if args.command == "symbol-query":
            report = analyze_symbol_query(
                args.query,
                index_path=args.atlas,
                kind=args.kind,
                limit=args.limit,
                with_calls=args.with_calls,
                exact=args.exact,
                path=args.path,
            )
            rendered = (
                render_symbol_query_json(report)
                if args.format == "json"
                else render_symbol_query_text(report)
            )
            print(rendered, end="")
            return 0
        if args.command == "tour":
            project = args.project.expanduser().resolve()
            if args.tour_command == "create":
                tour_path = create_tour(project, args.name, args.out)
                print(f"已创建路线“{args.name}”：{tour_path}")
                return 0

            if args.tour_command == "list":
                if args.tour:
                    tour_path = _resolve_tour_path(project, args.tour)
                    _print_tour_steps(load_tour(tour_path))
                else:
                    tours = list_tours(project)
                    if not tours:
                        print("尚无源码阅读路线；请运行 atlas tour create 创建。")
                    for item in tours:
                        route_path = Path(item["path"])
                        try:
                            display_path = route_path.relative_to(project).as_posix()
                        except ValueError:
                            display_path = str(route_path)
                        print(
                            f"{item['name']}（{item['step_count']} 步）  {display_path}"
                        )
                return 0

            tour_path = _resolve_tour_path(project, args.tour)
            if args.tour_command == "add":
                if args.symbol:
                    if args.start is not None or args.end is not None:
                        raise ValueError("添加符号步骤时不能同时指定 --start 或 --end")
                    step = add_symbol_step(
                        project,
                        tour_path,
                        args.symbol,
                        args.explanation,
                        path_filter=args.path_filter,
                        title=args.title,
                    )
                else:
                    if args.start is None or args.end is None:
                        raise ValueError(
                            "添加文件范围步骤时必须同时提供 --start 和 --end"
                        )
                    if args.path_filter:
                        raise ValueError("--path-filter 仅适用于 --symbol")
                    step = add_range_step(
                        project,
                        tour_path,
                        args.file,
                        args.start,
                        args.end,
                        args.explanation,
                        title=args.title,
                    )
                tour = load_tour(tour_path)
                position = next(
                    number
                    for number, item in enumerate(tour["steps"], start=1)
                    if item["id"] == step["id"]
                )
                print(
                    f"已添加第 {position} 步 [{step['id']}] {step['title']}："
                    f"{step['source']['path']}:{step['source']['start_line']}-"
                    f"{step['source']['end_line']}"
                )
                return 0

            if args.tour_command in {"move", "edit", "remove"}:
                tour = load_tour(tour_path)
                step_id = _tour_step_id(tour, args.step)
                if args.tour_command == "move":
                    step = move_step(tour_path, step_id, args.to)
                    print(f"已将步骤 [{step_id}] 调整到第 {args.to} 步")
                elif args.tour_command == "edit":
                    step = update_step(
                        tour_path,
                        step_id,
                        explanation=args.explanation,
                        title=args.title,
                    )
                    print(f"已更新第 {args.step} 步 [{step_id}] {step['title']}")
                else:
                    step = remove_step(tour_path, step_id)
                    print(f"已移除第 {args.step} 步 [{step_id}] {step['title']}")
                return 0

            if args.tour_command == "export":
                output = args.out or tour_path.with_suffix(".html")
                if not output.is_absolute():
                    output = project / output
                output = export_tour_html(project, tour_path, output)
                print(f"已导出离线源码阅读页：{output}")
                return 0
        if args.command in {"routes", "api-route-map"}:
            index = index_project(args.project)
            report = scan_routes(args.project, index=index)
            routes = report["routes"]
            if args.path:
                routes = [
                    route
                    for route in routes
                    if args.path.casefold() in str(route.get("path") or "").casefold()
                ]
            if args.method:
                method = args.method.upper()
                routes = [
                    route for route in routes if method in route.get("methods", [])
                ]
            if args.tag:
                routes = [
                    route for route in routes if args.tag in route.get("tags", [])
                ]
            if args.group:
                routes = [
                    route
                    for route in routes
                    if args.group.casefold() in str(route.get("group", "")).casefold()
                ]
            report["routes"] = routes

            html_output = args.html
            if args.format == "html" or args.out:
                html_output = args.out or html_output or args.project / "routes.html"
            if html_output is not None:
                output = html_output.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(render_route_map_html(report), encoding="utf-8")

            if args.legacy_json:
                print(json.dumps(routes, ensure_ascii=False, indent=2))
            elif args.format == "json":
                print(
                    json.dumps(
                        {
                            key: value
                            for key, value in report.items()
                            if key != "sources"
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            elif args.format == "markdown":
                print(render_route_map_markdown(report), end="")
            elif args.format == "html":
                print(f"已生成离线接口地图：{html_output}")
            else:
                print(render_route_map_terminal(report), end="")
                if html_output:
                    print(f"\n已生成离线接口地图：{html_output}")
            return 0
        if args.command == "env-guide":
            report = analyze_env_guide(args.project)
            print(render_env_guide_terminal(report), end="")
            example, guide = write_env_guide_reports(report, args.output)
            print(f"\n已生成 {example}")
            print(f"已生成 {guide}")
            return 0
        if args.command == "env-map":
            report = analyze_env_map(args.project)
            print(render_env_map_terminal(report), end="")
            html_report, markdown_report = write_env_map_reports(report, args.output)
            print(f"\n已生成 {html_report}")
            print(f"已生成 {markdown_report}")
            return 0
        if args.command == "config-usage":
            report = analyze_config_usage(args.project)
            if args.name:
                report = filter_config_usage_report(report, args.name)
            rendered = (
                render_config_usage_terminal(report)
                if not args.name or report["variables"]
                else f"未找到环境变量“{args.name}”的确定读取位置。\n"
            )
            if args.output:
                output = args.output.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(rendered, encoding="utf-8")
            print(rendered, end="")
            if args.output:
                print(f"\n已保存报告：{output}")
            return 0
        if args.command in {"todo-map", "todo-browser"}:
            is_browser = args.command == "todo-browser"
            project = args.project.expanduser().resolve()
            if is_browser:
                index = None
                if args.atlas is not None:
                    atlas_path = args.atlas.expanduser().resolve()
                    index_path = (
                        atlas_path
                        if atlas_path.is_file() or atlas_path.name == "index.json"
                        else atlas_path / "index.json"
                    )
                    if not index_path.is_file():
                        raise ValueError(
                            f"索引文件不存在：{index_path}；请先运行 atlas scan。"
                        )
                    index = json.loads(index_path.read_text(encoding="utf-8"))
                report = scan_todo_browser(
                    project,
                    markers=["TODO", "FIXME", "HACK", *(args.marker or [])],
                    index=index,
                )
            else:
                report = scan_todo_map(
                    project,
                    markers=["TODO", "FIXME", "HACK", *(args.marker or [])],
                )
            report = filter_todos(
                report, tags=args.tag, path=args.path, keyword=args.keyword
            )
            html_output = args.html
            if args.format == "html" or html_output is not None:
                default_name = "todo-browser.html" if is_browser else "todo-map.html"
                html_output = html_output or project / ".atlas" / default_name
                html_output = html_output.expanduser()
                html_output.parent.mkdir(parents=True, exist_ok=True)
                html_output.write_text(render_todo_map_html(report), encoding="utf-8")

            markdown_output = args.markdown
            if markdown_output is not None:
                markdown_output = markdown_output.expanduser()
                markdown_output.parent.mkdir(parents=True, exist_ok=True)
                markdown_output.write_text(
                    render_todo_map_markdown(report), encoding="utf-8"
                )

            if args.format == "json":
                print(render_todo_map_json(report), end="")
            elif args.format == "html":
                print(f"已生成离线待办清单：{html_output}")
            elif args.format == "markdown":
                markdown = render_todo_map_markdown(report)
                if markdown_output is None:
                    print(markdown, end="")
                else:
                    print(f"已生成 Markdown 待办清单：{markdown_output}")
            else:
                print(
                    render_todo_map_terminal(
                        report,
                        source_root=project,
                        hyperlinks=sys.stdout.isatty(),
                    ),
                    end="",
                )
                if html_output is not None:
                    print(f"\n已生成离线待办清单：{html_output}")
                if markdown_output is not None:
                    print(f"已生成 Markdown 待办清单：{markdown_output}")
            return 0
        if args.command == "dead-code-candidates":
            project = args.project.expanduser().resolve()
            report = analyze_dead_code_candidates(project)
            html_output = (
                args.html.expanduser().resolve()
                if args.html is not None
                else project / ".atlas" / "dead-code-candidates.html"
            )
            csv_output = (
                args.csv.expanduser().resolve()
                if args.csv is not None
                else project / ".atlas" / "dead-code-candidates.csv"
            )
            html_output.parent.mkdir(parents=True, exist_ok=True)
            csv_output.parent.mkdir(parents=True, exist_ok=True)
            csv_output.write_text(
                render_dead_code_candidates_csv(report), encoding="utf-8"
            )
            csv_link = Path(os.path.relpath(csv_output, html_output.parent))
            html_output.write_text(
                render_dead_code_candidates_html(report, csv_link), encoding="utf-8"
            )

            print(
                f"扫描 {report['functions_scanned']} 个 Python 函数，"
                f"发现 {report['candidate_count']} 个未发现调用者的候选："
            )
            for candidate in report["candidates"]:
                flags = (
                    f"（{'；'.join(candidate['review_flags'])}）"
                    if candidate["review_flags"]
                    else ""
                )
                print(
                    f"  {candidate['path']}:{candidate['line']} "
                    f"{candidate['qualname']}{flags}"
                )
            print(report["note"])
            print(f"已生成 HTML 审阅清单：{html_output}")
            print(f"已生成 CSV 候选清单：{csv_output}")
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
            if args.format == "html":
                root = (atlas / index.get("source_root", "..")).resolve()
                output_directory = (
                    args.out.expanduser().resolve().parent if args.out else Path.cwd()
                )
                source_root = Path(os.path.relpath(root, output_directory)).as_posix()
                contents = render_html(graph, source_root=source_root)
            else:
                contents = render(graph)
            if args.out:
                output = args.out.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(contents, encoding="utf-8")
                print(f"Wrote {output}")
            else:
                print(contents, end="")
            return 0
        if args.command == "architecture-diagram":
            from atlas.architecture_diagram import render_mermaid

            from .architecture import build_graph

            atlas_path = args.atlas.expanduser().resolve()
            index_path = (
                atlas_path
                if atlas_path.is_file() or atlas_path.name == "index.json"
                else atlas_path / "index.json"
            )
            if not index_path.is_file():
                raise ValueError(f"索引文件不存在：{index_path}；请先运行 atlas scan。")
            index = json.loads(index_path.read_text(encoding="utf-8"))
            graph = index.get("architecture") or build_graph(index)
            contents = render_mermaid(
                graph,
                directory_depth=args.depth,
                directory=args.directory,
            )
            output = (
                args.out.expanduser()
                if args.out is not None
                else index_path.parent / "architecture-diagram.mmd"
            )
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(contents, encoding="utf-8")
            print(f"已生成目录模块关系 Mermaid 图：{output.resolve()}")
            return 0
        if args.command == "focused-map":
            from .focused_map import analyze as analyze_focused_map
            from .focused_map import render_markdown as render_focused_map_markdown

            report = analyze_focused_map(
                args.atlas,
                args.module,
                direction=args.direction,
                depth=args.depth,
            )
            contents = render_focused_map_markdown(report)
            if args.out is not None:
                output = args.out.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(contents, encoding="utf-8")
                print(f"已生成聚焦模块静态依赖图：{output.resolve()}")
            else:
                print(contents, end="")
            return 0
        if args.command == "graph":
            from atlas.module_graph import analyze as analyze_module_graph
            from atlas.module_graph.render import (
                render_html as render_module_graph_html,
            )

            root = args.root.expanduser().resolve()
            graph = analyze_module_graph(root)
            json_output = (
                args.json.expanduser()
                if args.json is not None
                else root / ".atlas" / "module-graph.json"
            )
            html_output = (
                args.html.expanduser()
                if args.html is not None
                else root / ".atlas" / "module-graph.html"
            )
            source_root = Path(
                os.path.relpath(root, html_output.resolve().parent)
            ).as_posix()
            if not source_root.endswith("/"):
                source_root += "/"
            json_output.parent.mkdir(parents=True, exist_ok=True)
            html_output.parent.mkdir(parents=True, exist_ok=True)
            json_output.write_text(
                json.dumps(graph, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            html_output.write_text(
                render_module_graph_html(graph, source_root=source_root),
                encoding="utf-8",
            )
            languages = sorted(
                {str(node.get("language", "未知")) for node in graph["nodes"]}
            )
            print(
                f"模块依赖图：{len(graph['nodes'])} 个模块，"
                f"{len(graph['edges'])} 条关系，语言：{', '.join(languages) or '无'}"
            )
            print(f"JSON：{json_output.resolve()}")
            print(f"离线 HTML：{html_output.resolve()}")
            return 0
        if args.command == "module-deps":
            from atlas.module_graph import (
                analyze as analyze_module_graph,
            )
            from atlas.module_graph import (
                direct_dependencies,
            )
            from atlas.module_graph.render import render_mermaid

            root = args.project.expanduser().resolve()
            graph = analyze_module_graph(root)
            for diagnostic in graph["parse_errors"]:
                print(
                    f"依赖图未完整分析：{diagnostic['path']}：{diagnostic['error']}",
                    file=sys.stderr,
                )
            result = direct_dependencies(graph, args.module)
            if args.format == "mermaid":
                contents = render_mermaid(result)
            else:
                module = result["module"]
                dependencies = result["dependencies"]
                lines = [
                    f"模块：{module['id']}（{module['path']}）",
                    f"直接依赖（{len(dependencies)}）：",
                ]
                kind_names = {"import": "导入", "call": "调用"}
                for item in dependencies:
                    target = item["module"]
                    edge = item["edge"]
                    kinds = "、".join(
                        kind_names.get(kind, kind) for kind in edge["kinds"]
                    )
                    lines.append(
                        f"  {target['id']}（{target['path']}；{kinds}，"
                        f"{edge['count']} 处）"
                    )
                if not dependencies:
                    lines.append("  （无已解析的项目内直接依赖）")
                contents = "\n".join(lines) + "\n"

            if args.out is not None:
                output = args.out.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(contents, encoding="utf-8")
                label = "Mermaid 图" if args.format == "mermaid" else "查询结果"
                print(f"已写入{label}：{output.resolve()}")
            else:
                print(contents, end="")
            return 0
        if args.command == "file-deps":
            from atlas.file_dependencies import analyze_file_dependencies

            root = args.project.expanduser().resolve()
            try:
                result = analyze_file_dependencies(root, args.file)
            except FileNotFoundError as error:
                raise ValueError(f"未找到项目内文件：{args.file}") from error

            file_info = result["file"]
            lines = [
                (
                    f"文件：{file_info.get('path', args.file)}（语言："
                    f"{file_info.get('language') or '未知'}）"
                )
            ]
            for key, label in (
                ("dependencies", "直接依赖"),
                ("dependents", "被依赖"),
            ):
                relations = result.get(key, [])
                lines.append(f"{label}（{len(relations)}）：")
                if not relations:
                    lines.append("  （无已解析的项目内关系）")
                    continue
                for relation in relations:
                    module = relation["module"]
                    module_id = module.get("id", module.get("path", "未知文件"))
                    module_path = module.get("path", "路径未知")
                    language = module.get("language") or "未知"
                    source_lines = (
                        "、".join(str(line) for line in relation.get("lines", []))
                        or "未知"
                    )
                    lines.append(
                        f"  {module_id}（{module_path}；语言：{language}；"
                        f"行号：{source_lines}）"
                    )
            if result.get("ambiguous_relations_omitted"):
                lines.append("提示：模块标识重复导致部分关系有歧义，已省略以避免误报。")
            lines.extend(
                [
                    "",
                    "提示：无法静态解析的导入不会列出；外部包、动态导入和 Rust 宏展开不在分析范围内。",
                ]
            )
            print("\n".join(lines))
            return 0
        if args.command in {"module-route", "module-dependency-route"}:
            from atlas.module_dependency_route import analyze as analyze_module_route

            report = analyze_module_route(
                args.project.expanduser().resolve(), args.source, args.target
            )
            path = report["path"]
            hops = len(report["edges"])
            if not path:
                relationship = "no_path"
                relationship_text = "无路径"
            elif hops == 0:
                relationship = "same_module"
                relationship_text = "同一模块"
            elif hops == 1:
                relationship = "direct_dependency"
                relationship_text = "直接依赖"
            else:
                relationship = "indirect_dependency"
                relationship_text = "间接依赖"
            if args.format == "json":
                output_report = {
                    **report,
                    "relationship": relationship,
                    "hops": hops if path else None,
                }
                contents = (
                    json.dumps(output_report, ensure_ascii=False, indent=2) + "\n"
                )
            else:
                source = report["source"]
                target = report["target"]
                lines = [
                    f"模块依赖路径：{source['id']} → {target['id']}",
                    f"关系类型：{relationship_text}",
                    f"总跳数：{hops if path else '无路径'}",
                    f"源模块：{source['id']}（{source['path']}）",
                    f"目标模块：{target['id']}（{target['path']}）",
                ]
                if path:
                    lines.append(f"路径：{' → '.join(path)}")
                else:
                    lines.append("路径：（无）")

                if report["edges"]:
                    lines.append("依赖边：")
                    for edge in report["edges"]:
                        if isinstance(edge["line"], int):
                            location = edge["path"] or "源码位置未知"
                            location += f":{edge['line']}"
                            if edge["statement"]:
                                location += f"，{edge['statement']}"
                        elif edge["path"]:
                            location = f"{edge['path']}，行号不可用"
                        else:
                            location = "源码位置信息不可用"
                        lines.append(
                            f"  {edge['source']} → {edge['target']}（{location}）"
                        )
                lines.extend(report["diagnostics"])
                contents = "\n".join(lines) + "\n"

            if args.out is not None:
                output = args.out.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(contents, encoding="utf-8")
                print(f"已写入模块依赖路径：{output}")
            else:
                print(contents, end="")
            return 0
        if args.command == "module-cycles":
            from atlas.module_cycle_reading_list import (
                analyze as analyze_module_cycles,
            )
            from atlas.module_cycle_reading_list import (
                render_markdown as render_module_cycles_markdown,
            )
            from atlas.module_cycle_reading_list import (
                render_text as render_module_cycles_text,
            )

            root = args.project.expanduser().resolve()
            if not root.is_dir():
                parser.error(f"项目目录不存在或不是目录：{root}")
            if args.out is not None:
                output = args.out.expanduser().resolve()
                if output == root or root in output.parents:
                    parser.error("报告输出路径必须位于被分析项目目录之外")

            report = analyze_module_cycles(root, args.module, limit=args.limit)
            contents = (
                render_module_cycles_markdown(report)
                if args.format == "markdown"
                else render_module_cycles_text(report)
            )
            if args.out is not None:
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(contents, encoding="utf-8")
                print(f"已写入模块循环阅读清单：{output}")
            else:
                print(contents, end="")
            return 0
        if args.command == "module-impact":
            from atlas.module_impact import analyze as analyze_module_impact
            from atlas.module_impact import (
                render_markdown as render_module_impact_markdown,
            )
            from atlas.module_impact import render_text as render_module_impact_text

            root = args.project.expanduser().resolve()
            report = analyze_module_impact(root, args.module)
            contents = (
                render_module_impact_markdown(report)
                if args.format == "markdown"
                else render_module_impact_text(report)
            )
            if args.out is not None:
                output = args.out.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(contents, encoding="utf-8")
                print(f"已写入模块影响报告：{output}")
            else:
                print(contents, end="")
            return 0
        if args.command == "module-risk-heatmap":
            from atlas.module_risk_heatmap import analyze as analyze_module_risk_heatmap
            from atlas.module_risk_heatmap import (
                render_markdown as render_module_risk_heatmap_markdown,
            )
            from atlas.module_risk_heatmap import (
                render_terminal as render_module_risk_heatmap_terminal,
            )

            report = analyze_module_risk_heatmap(
                args.project.expanduser().resolve(),
                since=args.since,
                until=args.until,
            )
            contents = (
                render_module_risk_heatmap_markdown(report)
                if args.format == "markdown"
                else render_module_risk_heatmap_terminal(report)
            )
            if args.out is not None:
                output = args.out.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(contents, encoding="utf-8")
                print(f"已写入模块风险热图报告：{output}")
            else:
                print(contents, end="")
            return 0
        if args.command == "dependency-map":
            if args.format == "mermaid" and args.html is not None:
                parser.error(
                    "--html 仅适用于 HTML 输出，请将 Mermaid 输出路径传给 --out"
                )

            from atlas.dependency_map import render_html as render_dependency_map_html
            from atlas.dependency_map import (
                render_mermaid as render_dependency_map_mermaid,
            )
            from codebase_atlas.dependency_map import analyze as analyze_dependency_map

            root = args.project.expanduser().resolve()
            graph = analyze_dependency_map(root)
            for diagnostic in graph["parse_errors"]:
                print(
                    f"依赖图未完整分析：{diagnostic['path']}：{diagnostic['error']}",
                    file=sys.stderr,
                )
            if args.format == "mermaid":
                contents = render_dependency_map_mermaid(graph)
                if args.out is None:
                    print(contents, end="")
                else:
                    output = args.out.expanduser().resolve()
                    output.parent.mkdir(parents=True, exist_ok=True)
                    output.write_text(contents, encoding="utf-8")
                    print(f"已生成模块依赖 Mermaid 图 {output}")
                return 0

            output_path = args.out if args.out is not None else args.html
            html_output = (
                output_path.expanduser().resolve()
                if output_path is not None
                else root / ".atlas" / "dependency-map.html"
            )
            source_root = Path(os.path.relpath(root, html_output.parent)).as_posix()
            html_output.parent.mkdir(parents=True, exist_ok=True)
            html_output.write_text(
                render_dependency_map_html(graph, source_root=source_root),
                encoding="utf-8",
            )
            print(f"已生成可点击的模块依赖图：{html_output}")
            return 0
        if args.command == "architecture-report":
            root = args.project.expanduser().resolve()
            html_output = (
                args.html.expanduser().resolve()
                if args.html is not None
                else root / ".atlas" / "architecture-report.html"
            )
            report = generate_architecture_report(root, html_output)
            print(
                "已生成项目技术栈概览："
                f"{len(report['languages'])} 种语言，"
                f"{len(report['frameworks'])} 个框架，"
                f"{len(report['dependencies'])} 项依赖，"
                f"{len(report['key_files'])} 个关键文件"
            )
            print(f"离线 HTML：{html_output}")
            return 0
        if args.command == "repository-tour":
            report = analyze_repository_tour(args.project)
            content = (
                render_repository_tour_markdown(report)
                if args.format == "markdown"
                else render_repository_tour_json(report)
            )
            if args.output is None:
                print(content, end="" if content.endswith("\n") else "\n")
            else:
                output = args.output.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(content, encoding="utf-8")
                print(f"已生成仓库导览：{output}")
            return 0
        if args.command == "module-guide":
            report = analyze_module_guide(args.project)
            content = (
                render_module_guide_markdown(report)
                if args.format == "markdown"
                else render_module_guide_json(report)
            )
            if args.output is None:
                print(content, end="" if content.endswith("\n") else "\n")
            else:
                output = args.output.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(content, encoding="utf-8")
                print(f"已生成模块导览：{output}")
            return 0
        if args.command == "large-files":
            root = args.project.expanduser().resolve()
            report = analyze_large_file_report(
                root, sort_by=args.sort, limit=args.limit
            )
            html_output = (
                args.html.expanduser().resolve()
                if args.html is not None
                else root / ".atlas" / "large-files.html"
            )
            source_root = Path(os.path.relpath(root, html_output.parent)).as_posix()
            html_output.parent.mkdir(parents=True, exist_ok=True)
            html_output.write_text(
                render_large_file_report_html(report, source_root=source_root),
                encoding="utf-8",
            )
            print(
                f"已生成大文件与代码行数报告：按{report['sort_label']}降序，"
                f"显示 {len(report['files'])} / {report['total_files']} 个文件"
            )
            print(f"离线 HTML：{html_output}")
            return 0
        if args.command == "hotspots":
            root = args.repo.expanduser().resolve()
            html_output = (
                args.html.expanduser().resolve()
                if args.html is not None
                else root / ".atlas" / "change-hotspots.html"
            )
            report = analyze_change_hotspots(root, args.revision_range)
            repository_root = Path(
                report.get("git_root", report.get("project", root))
            ).resolve()
            source_root = Path(
                os.path.relpath(repository_root, html_output.parent)
            ).as_posix()
            if not source_root.endswith("/"):
                source_root += "/"
            html_output.parent.mkdir(parents=True, exist_ok=True)
            html_output.write_text(
                render_change_hotspots_html(report, source_root=source_root),
                encoding="utf-8",
            )
            print(
                f"已分析提交范围 {args.revision_range}，生成变更热点报告：{html_output}"
            )
            return 0
        if args.command == "churn":
            if args.until is not None and args.since is None:
                raise ValueError("--until 必须与 --since 一起使用。")
            history = GitHistory(args.repo)
            report = history.file_churn(
                revision_range=args.revision_range,
                since=args.since,
                until=args.until,
                limit=args.limit,
            )
            print(_render_file_churn_text(report), end="")
            if args.output is not None:
                output = args.output.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(_render_file_churn_markdown(report), encoding="utf-8")
                print(f"已写入 Markdown 报告：{output.resolve()}")
            return 0
        if args.command == "module-reference":
            root = args.project.expanduser().resolve()
            html_output = (
                args.html.expanduser().resolve()
                if args.html is not None
                else root / ".atlas" / "module-reference" / f"{args.module}.html"
            )
            output = generate_module_reference(root, args.module, html_output)
            print(f"已生成模块接口速查页：{output}")
            return 0
        if args.command == "history":
            if args.history_command == "view":
                report = analyze_history_view(
                    args.repo,
                    args.query,
                    kind=args.kind,
                    limit=args.limit,
                    atlas_dir=args.atlas,
                )
                if args.format == "json":
                    print(json.dumps(report, indent=2, ensure_ascii=False))
                else:
                    print(render_history_view_text(report), end="")
                if args.html is not None:
                    output = args.html.expanduser()
                    output.parent.mkdir(parents=True, exist_ok=True)
                    output.write_text(
                        render_history_view_html(report), encoding="utf-8"
                    )
                    print(
                        f"已生成离线 HTML 演进报告：{output.resolve()}",
                        file=sys.stderr if args.format == "json" else sys.stdout,
                    )
                return 0
            history = GitHistory(args.repo)
            if args.history_command == "file":
                if (args.start is None) != (args.end is None):
                    raise ValueError("--start 和 --end 必须同时提供。")
                result = analyze_file_history(
                    args.repo,
                    args.path,
                    limit=args.limit,
                    commit=args.commit,
                )
                if args.start is not None:
                    ranged_history = history.file_history(
                        args.path, start=args.start, end=args.end, limit=args.limit
                    )
                    ranged_hashes = {
                        commit["hash"] for commit in ranged_history.get("commits", [])
                    }
                    result["commits"] = [
                        commit
                        for commit in result.get("commits", [])
                        if commit.get("hash") in ranged_hashes
                    ]
                result.setdefault("query", args.path)
                result.setdefault("kind", "file")
                if args.json:
                    print(json.dumps(result, indent=2, ensure_ascii=False))
                else:
                    print(_render_file_history_text(result), end="")
                if args.html is not None:
                    output = args.html.expanduser()
                    output.parent.mkdir(parents=True, exist_ok=True)
                    html_report = result
                    selected = result.get("selected_commit")
                    if (
                        args.commit is not None
                        and isinstance(selected, dict)
                        and selected.get("available") is not False
                    ):
                        html_report = {**result, "commits": [selected]}
                    output.write_text(
                        render_history_view_html(html_report), encoding="utf-8"
                    )
                    print(
                        f"已生成离线文件历史页：{output.resolve()}",
                        file=sys.stderr if args.json else sys.stdout,
                    )
                return 0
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
            elif args.history_command == "symbol":
                print(
                    f"History for {result.get('symbol', {}).get('qualname', args.symbol)}"
                )
                if not result.get("available"):
                    print(result.get("reason") or "History unavailable.")
                for commit in result.get("commits", []):
                    print(f"{commit.get('short_hash', '')} {commit.get('subject', '')}")
            else:
                print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0
        if args.command == "git-ownership":
            report = analyze_git_ownership(
                args.project,
                since=args.since,
                until=args.until,
                directory=args.directory,
            )
            print(render_git_ownership_text(report), end="")
            project = Path(report["project"])
            output = args.html or project / ".atlas" / "git-ownership.html"
            output = output.expanduser()
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(render_git_ownership_html(report), encoding="utf-8")
            print(f"已生成可筛选的 Git 目录贡献者报告：{output.resolve()}")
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
        if args.command == "api-diff":
            report = compare_api_versions(args.repo, args.base, args.head)
            if not report.get("available"):
                raise ValueError(report.get("reason") or "无法生成接口差异报告。")
            content = (
                render_api_diff_markdown(report)
                if args.format == "markdown"
                else render_api_diff_terminal(report)
                if args.format == "terminal"
                else json.dumps(report, ensure_ascii=False, indent=2)
            )
            if args.output is None:
                print(content, end="" if content.endswith("\n") else "\n")
            else:
                output = args.output.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(content, encoding="utf-8")
                print(f"已生成公开接口差异报告：{output}")
            return 0
        if args.command == "signature-diff":
            report = compare_signature_versions(
                args.repo, args.base, args.head, paths=args.path
            )
            if not report.get("available"):
                raise ValueError(report.get("reason") or "无法生成签名差异报告。")
            renderers = {
                "terminal": render_signature_terminal,
                "markdown": render_signature_markdown,
                "json": render_signature_json,
            }
            content = renderers[args.format](report)
            if args.output is None:
                print(content, end="" if content.endswith("\n") else "\n")
            else:
                output = args.output.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(content, encoding="utf-8")
                print(f"已生成公开签名差异报告：{output}")
            return 0
        if args.command == "git-changed-symbols":
            report = analyze_change_impact(
                args.repo,
                base=args.base,
                head=args.head,
                include_changed_lines=True,
            )
            content = (
                render_changed_symbols_json(report)
                if args.format == "json"
                else render_changed_symbols_terminal(report)
            )
            if args.output is None:
                print(content, end="" if content.endswith("\n") else "\n")
            else:
                output = args.output.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(content, encoding="utf-8")
                print(f"已生成 Git 变更符号报告：{output}")
            return 0
        if args.command == "change-impact":
            if args.working_tree and args.head is not None:
                parser.error("--working-tree 不能与 --head 同时使用")
            if not args.working_tree and args.head is None:
                parser.error("使用 --base 时必须同时指定 --head")
            report = analyze_change_impact(
                args.repo,
                base=args.base,
                head=args.head,
                working_tree=args.working_tree,
                files=args.file,
            )
            print(render_change_impact_terminal(report), end="")
            output = args.html or args.repo / ".atlas" / "change-impact.html"
            output = output.expanduser()
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(render_change_impact_html(report), encoding="utf-8")
            print(f"已生成离线 HTML 报告：{output}")
            return 0
        if args.command in {"change-module-impact", "compare-ref-impact"}:
            has_files = bool(args.file)
            has_base = args.base is not None
            has_head = args.head is not None
            if args.working_tree and (has_files or has_base or has_head):
                parser.error("--working-tree 不能与 --file、--base 或 --head 同时使用")
            if has_files and (has_base or has_head):
                parser.error("--file 不能与 --base 或 --head 同时使用")
            if has_base != has_head:
                parser.error("使用 --base 和 --head 时必须同时指定两者")
            if not args.working_tree and not has_files and not (has_base and has_head):
                parser.error(
                    "必须指定 --file、--working-tree，或同时指定 --base 和 --head"
                )

            repo = args.repo.expanduser().resolve()
            atlas_path = args.atlas.expanduser() if args.atlas else repo / ".atlas"
            atlas_path = atlas_path.resolve()
            index_path = (
                atlas_path
                if atlas_path.is_file() or atlas_path.name == "index.json"
                else atlas_path / "index.json"
            )
            if not index_path.is_file():
                raise ValueError(
                    f"索引文件不存在：{index_path}；请先运行 scan 命令 "
                    f"（codebase-atlas scan {repo}）生成索引。"
                )
            index = json.loads(index_path.read_text(encoding="utf-8"))

            if has_files:
                changed_files = _validate_module_change_files(repo, args.file, index)
            else:
                if args.working_tree:
                    revision_range = ["HEAD"]
                else:
                    revision_range = []
                    for label, revision in (("base", args.base), ("head", args.head)):
                        resolved = subprocess.run(
                            [
                                "git",
                                "-C",
                                str(repo),
                                "rev-parse",
                                "--verify",
                                "--end-of-options",
                                f"{revision}^{{commit}}",
                            ],
                            capture_output=True,
                            check=False,
                        )
                        if resolved.returncode:
                            detail = os.fsdecode(resolved.stderr).strip()
                            raise ValueError(
                                f"无法解析 {label} 修订 {revision!r}：{detail or repo}"
                            )
                        revision_range.append(os.fsdecode(resolved.stdout).strip())
                result = subprocess.run(
                    [
                        "git",
                        "-C",
                        str(repo),
                        "diff",
                        "--name-only",
                        "-z",
                        "--no-renames",
                        "--diff-filter=ACDMRTUXB",
                        *revision_range,
                        "--",
                    ],
                    capture_output=True,
                    check=False,
                )
                if result.returncode:
                    detail = os.fsdecode(result.stderr).strip()
                    raise ValueError(f"无法获取 Git 变更文件：{detail or repo}")
                changed_files = [
                    os.fsdecode(path) for path in result.stdout.split(b"\0") if path
                ]
                if args.working_tree:
                    untracked = subprocess.run(
                        [
                            "git",
                            "-C",
                            str(repo),
                            "ls-files",
                            "--others",
                            "--exclude-standard",
                            "-z",
                        ],
                        capture_output=True,
                        check=False,
                    )
                    if untracked.returncode:
                        detail = os.fsdecode(untracked.stderr).strip()
                        raise ValueError(f"无法获取 Git 未跟踪文件：{detail or repo}")
                    changed_files.extend(
                        os.fsdecode(path)
                        for path in untracked.stdout.split(b"\0")
                        if path
                    )
                    changed_files = sorted(set(changed_files))
            report = analyze_module_change_impact(index, changed_files)
            content = (
                render_module_change_impact_markdown(report)
                if args.format == "markdown"
                else (
                    render_module_change_impact_json(report)
                    if args.format == "json"
                    else render_module_change_impact_text(report)
                )
            )
            if args.out is None:
                print(content, end="" if content.endswith("\n") else "\n")
            else:
                output = args.out.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(content, encoding="utf-8")
                print(f"已写入变更模块影响报告：{output}")
            return 0
        if args.command == "change-impact-query":
            if args.working_tree:
                mode = "working-tree"
                paths = _tracked_working_tree_paths(args.repo)
                clean_message = (
                    "当前工作区没有已跟踪文件的改动。" if not paths else None
                )
                reports, unavailable, entries = _collect_change_impact_query_files(
                    args.repo, paths, args.atlas
                )
            elif args.file:
                mode = "file"
                clean_message = None
                reports, unavailable, entries = _collect_change_impact_query_files(
                    args.repo, args.file, args.atlas
                )
            else:
                mode = "symbol"
                clean_message = None
                report = analyze_change_impact_query(
                    args.repo,
                    symbol_query=args.symbol,
                    index_path=args.atlas,
                )
                reports = [report]
                unavailable = []
                entries = [("report", report)]

            if args.format == "json":
                content = _change_impact_query_json(
                    mode,
                    reports,
                    unavailable,
                    message=clean_message or "",
                )
            else:
                content = _render_change_impact_query_entries(
                    entries, args.format, clean_message
                )
            print(content, end="")
            if args.markdown is not None:
                output = args.markdown.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                markdown = _render_change_impact_query_entries(
                    entries, "markdown", clean_message
                )
                output.write_text(markdown, encoding="utf-8")
                print(f"已写入 Markdown 报告：{output}", file=sys.stderr)
            return 0
        if args.command == "change-review-map":
            try:
                report = analyze_change_review_map(
                    args.repo,
                    base=args.base,
                    files=args.file,
                )
                content = (
                    render_change_review_map_markdown(report)
                    if args.format == "markdown"
                    else json.dumps(report, ensure_ascii=False, indent=2) + "\n"
                )
                if args.output is None:
                    print(content, end="" if content.endswith("\n") else "\n")
                else:
                    output = _write_change_review_map(
                        Path(report["repo"]), args.output, content
                    )
                    print(f"已生成变更审查地图：{output}")
            except (OSError, ValueError) as error:
                print(f"无法生成变更审查地图：{error}", file=sys.stderr)
                return 2
            return 0
        if args.command == "changed-files-test-map":
            if args.working_tree and (args.base is not None or args.head is not None):
                parser.error("--working-tree 不能与 --base 或 --head 同时使用")
            if args.base is None and args.head is None and not args.working_tree:
                parser.error("必须指定 --working-tree，或同时指定 --base 和 --head")
            if args.base is None and args.head is not None:
                parser.error("使用 --head 时必须同时指定 --base")
            if args.base is not None and args.head is None:
                parser.error("使用 --base 时必须同时指定 --head")

            report = analyze_changed_files_test_map(
                args.repo,
                working_tree=args.working_tree,
                base=args.base,
                head=args.head,
                files=args.file,
            )
            print(render_changed_files_test_map_terminal(report), end="")
            if args.markdown is not None:
                output = args.markdown.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(
                    render_changed_files_test_map_markdown(report), encoding="utf-8"
                )
                print(f"已生成变更文件测试地图：{output}")
            return 0
        if args.command == "revision-dependency-diff":
            report = analyze_revision_dependency_diff_git(
                args.repo,
                base=args.base,
                head=args.head,
            )
            content = (
                render_revision_dependency_diff_markdown(report)
                if args.format == "markdown"
                else render_revision_dependency_diff_text(report)
            )
            if args.out is None:
                print(content, end="" if content.endswith("\n") else "\n")
            else:
                output = args.out.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(content, encoding="utf-8")
                print(f"已写入依赖边差异报告：{output}")
            return 0
        if args.command == "working-tree-impact":
            report = analyze_working_tree_impact(
                args.repo,
                scope=args.scope,
                index_path=args.atlas,
            )
            print(render_working_tree_impact_text(report), end="")
            if args.output is not None:
                index_path = (
                    Path(report["index_path"])
                    if report.get("index_path") is not None
                    else None
                )
                output = _write_working_tree_impact_checklist(
                    Path(report["project"]),
                    index_path,
                    args.output,
                    render_working_tree_impact_checklist(report),
                )
                print(f"已生成工作区改动影响检查清单：{output}")
            return 0
        if args.command == "impact":
            if args.head is not None and args.base is None:
                parser.error("使用 --head 时必须同时指定 --base")
            if args.base is not None:
                if args.root is not None and args.target is not None:
                    parser.error(
                        "提交比较请通过仓库目录位置参数或 --root 指定目录，不能同时使用"
                    )
                symbol_options = (
                    ("--symbol", args.symbol),
                    ("--depth", args.depth),
                    ("--direction", args.direction),
                    ("--package", args.package),
                    ("--file-type", args.file_type),
                    ("--kind", args.kind),
                    ("--changed", args.changed),
                    ("--scope", args.scope),
                )
                unsupported_options = [
                    option for option, value in symbol_options if value is not None
                ]
                if unsupported_options:
                    parser.error(
                        "Git 提交比较模式不支持符号查询选项："
                        + "、".join(unsupported_options)
                    )
                if args.html is not None or args.format == "html":
                    parser.error(
                        "Git 提交比较模式不支持 HTML，请使用 text、json 或 markdown"
                    )
                if args.format not in (None, "text", "json", "markdown"):
                    parser.error("Git 提交比较模式仅支持 text、json 或 markdown 格式")
                repository = args.root
                if repository is None:
                    repository = (
                        Path(args.target)
                        if args.target is not None
                        else _impact_root_from_cwd()
                    )
                report = analyze_git_module_change_impact(
                    repository,
                    base=args.base,
                    head=args.head or "HEAD",
                )
                git_renderers = {
                    "text": render_module_change_impact_text,
                    "json": render_module_change_impact_json,
                    "markdown": render_module_change_impact_markdown,
                }
                output = git_renderers[args.format or "text"](report)
                if args.output is not None:
                    output_path = args.output.expanduser()
                    output_path.parent.mkdir(parents=True, exist_ok=True)
                    output_path.write_text(output, encoding="utf-8")
                    print(f"已写入影响报告：{output_path}")
                else:
                    print(output, end="")
                return 0
            elif args.target is None:
                parser.error(
                    "符号查询必须提供符号或项目目录；比较 Git 提交请指定 --base"
                )
            depth = args.depth if args.depth is not None else 1
            direction = args.direction or "both"
            scope = args.scope or "all"
            legacy_invocation = args.symbol is not None
            if legacy_invocation:
                if args.root is not None:
                    parser.error(
                        "请使用 符号 --root 目录，或 项目目录 --symbol 符号，不能混用"
                    )
                if args.html is not None or args.format == "html":
                    report = analyze_impact_report(
                        args.target,
                        args.symbol,
                        depth=depth,
                        scope=scope,
                    )
                    output = render_impact_html(report)
                else:
                    report = analyze_impact(
                        args.target,
                        args.symbol,
                        depth=depth,
                        direction=direction,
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
                        parser.error("旧格式 impact 不支持此输出格式")
                    output = render(report)
            else:
                if args.html is not None and args.format not in (None, "html"):
                    parser.error("--html 不能与非 HTML 的 --format 同时使用")
                report = analyze_impact_report(
                    args.root or _impact_root_from_cwd(),
                    args.target,
                    depth=depth,
                    scope=scope,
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
                    parser.error("符号优先 impact 仅支持 terminal、text、json 或 html")
                output = renderers[format_name](report)

            output_path = args.html or args.output
            if output_path is not None:
                output_path = output_path.expanduser()
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_text(output, encoding="utf-8")
                print(f"已写入影响报告：{output_path}")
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
        if args.command == "symbol-impact":
            index_path = args.atlas or args.project / ".atlas"
            report = analyze_symbol_impact_report(
                args.project,
                args.symbol,
                index_path=index_path,
                depth=args.depth,
            )
            print(render_symbol_impact_text(report), end="")
            if args.markdown is not None:
                output = args.markdown.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(
                    render_symbol_impact_markdown(report), encoding="utf-8"
                )
                print(f"已写入 Markdown 报告：{output}")
            return 0
        if args.command == "symbol-usage":
            try:
                report = analyze_symbol_usage(args.symbol, index_path=args.atlas)
            except ValueError as error:
                if not str(error).startswith("未找到符号："):
                    raise
                rendered = f"没有找到符号“{args.symbol}”的定义或引用。\n"
            else:
                rendered = render_symbol_usage_markdown(report)
            if args.output is not None:
                output = args.output.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(rendered, encoding="utf-8")
                print(f"已保存符号引用报告：{output}")
            else:
                print(rendered, end="")
            return 0
        if args.command == "symbol-context":
            if args.line is not None and args.path is None:
                parser.error("使用 --line 时必须同时指定 --path")
            report = analyze_symbol_context_pack(
                args.symbol,
                index_path=args.atlas,
                path=args.path,
                line=args.line,
            )
            rendered = render_symbol_context_pack_markdown(report)
            if args.output is not None:
                output = _write_symbol_context_pack(args.atlas, args.output, rendered)
                print(f"已保存符号上下文包：{output}")
            else:
                print(rendered, end="")
            return 0
        if args.command == "symbol-call-path":
            report = analyze_symbol_call_path(
                args.project,
                from_symbol=args.from_symbol,
                to_symbol=args.to_symbol,
                from_file=args.from_file,
                from_line=args.from_line,
                to_file=args.to_file,
                to_line=args.to_line,
                index_path=args.atlas,
                root_path=args.project,
                max_depth=args.max_depth,
                max_paths=args.max_paths,
            )
            rendered = (
                render_symbol_call_path_json(report)
                if args.format == "json"
                else render_symbol_call_path_text(report)
            )
            if args.out is not None:
                output = args.out.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(rendered, encoding="utf-8")
                print(f"已写入调用路径结果：{output}")
            else:
                print(rendered, end="")
            return 0
        if args.command == "callers":
            report = analyze_callers(
                args.project,
                symbol=args.symbol,
                file=args.file,
                line=args.line,
                depth=args.depth,
                index_path=args.atlas,
                root_path=args.project,
            )
            print(render_callers_text(report), end="")
            if args.html is not None:
                output = args.html.expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(
                    render_callers_html(report, args.project), encoding="utf-8"
                )
                print(f"已写入离线 HTML 报告：{output}")
            return 0
        if args.command == "direct-callers":
            if "." not in args.symbol:
                raise ValueError(
                    "--symbol 必须使用模块限定名，格式为 模块名.顶层函数名"
                )
            report = analyze_callers(
                args.project,
                symbol=args.symbol,
                depth=1,
                index_path=args.atlas,
                root_path=args.project,
            )
            target = report["symbol"]
            if (
                "." in target["qualname"]
                or args.symbol.casefold()
                != f"{target['module']}.{target['qualname']}".casefold()
            ):
                raise ValueError(
                    "--symbol 必须精确指定模块中的顶层函数，格式为 模块名.函数名"
                )
            print(render_callers_text(report), end="")
            print(
                "静态分析边界：仅确认可解析的直接调用；动态属性调用、星号导入等"
                "形式可能无法识别。零结果不代表无人调用。"
            )
            return 0
        if args.command == "serve":
            from .server import serve

            serve(args.atlas, args.host, args.port)
            return 0
    except (OSError, TypeError, ValueError) as error:
        if args.command == "traceback" and isinstance(error, OSError):
            parser.error(
                f"无法读取 traceback 文件或创建报告文件："
                f"{error.filename or args.stack_file}"
            )
        if args.command == "focused-map" and isinstance(error, OSError):
            parser.error(
                f"无法读取索引或写入 Markdown 文件：{error.filename or args.atlas}"
            )
        if args.command == "module-cycles" and isinstance(error, OSError):
            parser.error(f"无法读取项目或写入报告：{error.filename or args.project}")
        parser.error(str(error))
    return 2


def endpoint_main(argv: list[str] | None = None) -> int:
    """Run the focused endpoint list and source inspection command."""
    parser = _ChineseArgumentParser(
        prog="atlas-endpoints", description="查看项目中的 HTTP 路由和处理函数。"
    )
    commands = parser.add_subparsers(
        dest="action", required=True, parser_class=_ChineseArgumentParser
    )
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
