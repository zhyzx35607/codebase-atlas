"""Find statically resolvable Python callers and render offline reports."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from atlas.symbol_calls import analyze as analyze_symbol_calls
from atlas.symbol_calls import render_html as render_symbol_calls_html


def analyze(
    project: str | Path,
    *,
    index_path: str | Path | None = None,
    root_path: str | Path | None = None,
    symbol: str | None = None,
    file: str | None = None,
    line: int | None = None,
    depth: int = 2,
) -> dict[str, Any]:
    """Return direct and upstream callers, keeping unresolved calls separate."""
    if depth < 1:
        raise ValueError("--depth 必须是大于 0 的整数")
    report = analyze_symbol_calls(
        project,
        index_path=index_path,
        root_path=root_path,
        symbol=symbol,
        file=file,
        line=line,
        direction="incoming",
        depth=depth,
    )
    return report


def render_text(report: dict[str, Any]) -> str:
    symbol = report["symbol"]
    lines = [
        f"函数调用者：{symbol['module']}.{symbol['qualname']}",
        f"目标位置：{symbol['path']}:{symbol['line']}",
        f"展开深度：{report['depth']}（直接调用者为第 1 层）",
        "",
    ]
    if report["callers"]:
        for edge in report["callers"]:
            caller = edge["caller"]
            lines.extend(
                [
                    f"第 {edge['depth']} 层：{caller['module']}.{caller['qualname']}（{caller['path']}:{caller['line']}）",
                    f"  调用位置：{edge['path']}:{edge['line']}",
                    f"  调用语句：{edge['source']}",
                ]
            )
    else:
        lines.append("未发现可静态解析的调用者。")
    lines.extend(["", "所选函数内部的动态或未解析调用（不作为调用者计入调用链）："])
    for item in report["unresolved"]:
        lines.extend(
            [
                f"{item['caller']['module']}.{item['caller']['qualname']} → {item['target']}（{item['path']}:{item['line']}）：{item['reason']}",
                f"  调用语句：{item['source']}",
            ]
        )
    if not report["unresolved"]:
        lines.append("无。")
    return "\n".join(lines) + "\n"


def render_html(report: dict[str, Any], project_root: str | Path) -> str:
    """Reuse the source-link and source-inspection view shared with symbols."""
    return render_symbol_calls_html(report, project_root)
