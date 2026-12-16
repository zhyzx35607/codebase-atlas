"""Chinese terminal and Markdown renderers for module risk reports."""

from __future__ import annotations

from typing import Any


def _date_range(report: dict[str, Any]) -> str:
    since = report.get("since")
    until = report.get("until")
    if since and until:
        return f"{since} 至 {until}（UTC）"
    if since:
        return f"自 {since} 起（UTC）"
    if until:
        return f"截至 {until}（UTC）"
    return "全部可达历史"


def render_text(report: dict[str, Any]) -> str:
    """Render a concise Chinese terminal report."""
    modules = report.get("modules", [])
    lines = [
        "模块风险热力图",
        f"仓库：{report.get('git_root', report.get('project', ''))}",
        f"时间范围：{_date_range(report)}",
        f"提交：{int(report.get('commit_count', 0))} 次；变更模块文件：{int(report.get('changed_file_count', 0))} 个；模块：{len(modules)} 个",
        "风险分 = 提交频率 × 依赖复杂度（直接依赖数 + 被依赖数）",
    ]
    if report.get("empty_history") or not report.get("commit_count"):
        lines.extend(["", "该时间范围内没有可统计的模块变更提交；提交频率为 0。"])
    if modules:
        lines.extend(["", "模块（按风险分降序）："])
        for rank, module in enumerate(modules, start=1):
            lines.append(
                f"{rank}. {module.get('name', module['id'])}（{module.get('path', '路径未知')}）"
            )
            lines.append(
                f"   风险分：{int(module['risk_score'])}；提交频率：{int(module['commit_frequency'])} 次；"
                f"依赖复杂度：{int(module['dependency_complexity'])} "
                f"（依赖 {int(module['dependency_count'])}，被依赖 {int(module['dependent_count'])}）"
            )
    else:
        lines.extend(["", "没有发现可分析的模块。"])
    return "\n".join(lines) + "\n"


def render_markdown(report: dict[str, Any]) -> str:
    """Render the report as a portable Chinese Markdown table."""
    modules = report.get("modules", [])
    lines = [
        "# 模块风险热力图",
        "",
        f"- 仓库：`{report.get('git_root', report.get('project', ''))}`",
        f"- 时间范围：{_date_range(report)}",
        f"- 提交：{int(report.get('commit_count', 0))} 次；变更模块文件：{int(report.get('changed_file_count', 0))} 个",
        "- 风险分 = 提交频率 × 依赖复杂度（直接依赖数 + 被依赖数）",
        "",
    ]
    if report.get("empty_history") or not report.get("commit_count"):
        lines.extend(["该时间范围内没有可统计的模块变更提交；提交频率为 0。", ""])
    if not modules:
        lines.append("没有发现可分析的模块。")
        return "\n".join(lines).rstrip() + "\n"

    lines.extend(
        [
            "| 排名 | 模块 | 路径 | 提交频率 | 依赖复杂度 | 风险分 |",
            "| ---: | --- | --- | ---: | ---: | ---: |",
        ]
    )
    for rank, module in enumerate(modules, start=1):
        name = str(module.get("name", module["id"]))
        path = str(module.get("path", "路径未知"))
        name = name.replace("|", "\\|").replace("\n", " ")
        path = path.replace("|", "\\|").replace("\n", " ")
        complexity = (
            f"{int(module['dependency_complexity'])} "
            f"（依赖 {int(module['dependency_count'])}，被依赖 {int(module['dependent_count'])}）"
        )
        lines.append(
            f"| {rank} | {name} | `{path}` | {int(module['commit_frequency'])} | "
            f"{complexity} | {int(module['risk_score'])} |"
        )
    return "\n".join(lines) + "\n"


render_terminal = render_text

__all__ = ["render_markdown", "render_terminal", "render_text"]
