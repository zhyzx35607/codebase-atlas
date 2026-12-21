"""Terminal rendering for public API comparison reports."""

from __future__ import annotations

from typing import Any


def _location(location: dict[str, Any] | None) -> str:
    if not location:
        return "—"
    path = location.get("path", "?")
    line = location.get("line", "?")
    return f"{path}:{line}"


def _commit_label(version: dict[str, Any]) -> str:
    ref = version.get("ref", "?")
    commit = version.get("commit")
    if commit:
        return f"{ref}（{str(commit)[:12]}）"
    return str(ref)


def render_terminal(report: dict[str, Any]) -> str:
    """Render a public API comparison as concise Chinese terminal text."""
    if not report.get("available"):
        reason = str(report.get("reason") or "无法生成接口差异报告。")
        return f"公开接口差异报告\n{reason}\n"

    base = report.get("base") or {}
    head = report.get("head") or {}
    changes = report.get("changes") or []
    lines = [
        "公开接口差异报告",
        f"仓库：{report.get('repo', '')}",
        f"比较：{_commit_label(base)} → {_commit_label(head)}",
        f"变化：{len(changes)} 项",
    ]
    if not changes:
        lines.extend(["", "没有发现公开接口变化。"])
        return "\n".join(lines) + "\n"

    for item in changes:
        module = item.get("module", "?")
        name = item.get("name", "?")
        symbol = f"{module}.{name}" if module else str(name)
        lines.extend(
            [
                "",
                f"[{item.get('change', '变化')}] {item.get('kind', '符号')}：{symbol}",
            ]
        )
        change = item.get("change")
        if change == "删除":
            lines.append(f"  签名：{item.get('base_signature') or '—'}")
            lines.append(f"  位置：{_location(item.get('base_location'))}")
        elif change == "新增":
            lines.append(f"  签名：{item.get('head_signature') or '—'}")
            lines.append(f"  位置：{_location(item.get('head_location'))}")
        else:
            lines.append(f"  基准签名：{item.get('base_signature') or '—'}")
            lines.append(f"  目标签名：{item.get('head_signature') or '—'}")
            lines.append(f"  基准位置：{_location(item.get('base_location'))}")
            lines.append(f"  目标位置：{_location(item.get('head_location'))}")
    return "\n".join(lines) + "\n"


__all__ = ["render_terminal"]
