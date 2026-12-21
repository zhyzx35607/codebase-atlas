"""Path-filtered public signature comparison and report rendering."""

from __future__ import annotations

import json
from typing import Any

from atlas.api_diff import compare_python as compare_python_versions
from atlas.api_diff import render_markdown as render_api_diff_markdown
from atlas.api_diff import render_terminal as render_api_diff_terminal

REPORT_TITLE = "Python 函数与方法签名差异报告"
REPORT_NOTE = (
    "说明：本报告仅对照静态签名（含注解），不判断运行时兼容性，也不推测符号重命名。"
)


def compare(
    repo: str,
    base: str,
    head: str,
    paths: list[str] | None = None,
) -> dict[str, Any]:
    """Compare public Python functions and methods within optional path scopes."""
    return compare_python_versions(repo, base, head, paths=paths or None)


def _display_report(report: dict[str, Any]) -> dict[str, Any]:
    changes = report.get("changes")
    if not isinstance(changes, list):
        return report

    display_changes = []
    for change in changes:
        if not isinstance(change, dict):
            display_changes.append(change)
            continue
        display_change = dict(change)
        module = display_change.get("module")
        name = display_change.get("name")
        if (
            display_change.get("kind") == "函数"
            and isinstance(module, str)
            and isinstance(name, str)
            and "." not in name
            and module.rsplit(".", 1)[-1] == name
        ):
            display_change["module"] = module.rpartition(".")[0]
        display_changes.append(display_change)
    return {**report, "changes": display_changes}


def _with_title(content: str) -> str:
    lines = content.splitlines()
    if lines:
        lines[0] = f"# {REPORT_TITLE}" if lines[0].startswith("# ") else REPORT_TITLE
        lines.insert(1, "")
        lines.insert(2, REPORT_NOTE)
    return "\n".join(lines) + "\n"


def render_terminal(report: dict[str, Any]) -> str:
    return _with_title(render_api_diff_terminal(_display_report(report)))


def render_markdown(report: dict[str, Any]) -> str:
    return _with_title(render_api_diff_markdown(_display_report(report)))


def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2)


__all__ = ["compare", "render_json", "render_markdown", "render_terminal"]
