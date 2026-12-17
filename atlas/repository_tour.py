"""Build concise repository tour reports from Atlas's static analyzers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from atlas.architecture_report import _entry_files, _manifest_paths
from codebase_atlas.architecture.graph import build_graph
from codebase_atlas.indexer import index_project

_SCHEMA = "codebase-atlas.repository-tour.v1"


def analyze(project: str | Path) -> dict[str, Any]:
    """Summarize indexed modules, resolved dependencies, and likely entrypoints."""
    root = Path(project).expanduser().resolve()
    index = index_project(root)
    graph = build_graph(index)
    entry_files = _entry_files(root, index["modules"], _manifest_paths(root))
    modules = [
        {
            "id": node["id"],
            "path": node["path"],
            "package": node["package"],
            "language": node["language"],
        }
        for node in graph.get("nodes", [])
    ]
    dependencies = [
        {
            "source": edge["source"],
            "target": edge["target"],
            "kinds": edge["kinds"],
            "count": edge["count"],
        }
        for edge in graph.get("edges", [])
    ]
    entrypoints = [
        {
            "path": entry["path"],
            "line": entry["line"],
            "reason": entry["reason"],
        }
        for entry in entry_files
    ]
    notices = []
    if not modules:
        notices.append("未发现可索引的源码模块。")
    if not entrypoints:
        notices.append("未识别到常见项目入口点。")
    return {
        "schema": _SCHEMA,
        "repository": root.name,
        "modules": modules,
        "dependencies": dependencies,
        "entrypoints": entrypoints,
        "notices": notices,
    }


def render_markdown(report: dict[str, Any]) -> str:
    """Render a repository tour as a readable Markdown document."""
    repository = report.get("repository", "Repository")
    lines = [f"# {repository} 仓库导览", "", "## 模块"]
    modules = report.get("modules", [])
    if modules:
        lines.extend(
            [
                "| 模块 ID | 路径 | 包 | 语言 |",
                "| --- | --- | --- | --- |",
            ]
        )
        lines.extend(
            f"| `{module['id']}` | `{module['path']}` | `{module['package']}` | `{module['language']}` |"
            for module in modules
        )
    else:
        lines.append("暂无可展示的模块。")

    lines.extend(["", "## 模块依赖"])
    dependencies = report.get("dependencies", [])
    if dependencies:
        lines.extend(
            [
                "| 来源模块 | 目标模块 | 依赖类型 | 数量 |",
                "| --- | --- | --- | ---: |",
            ]
        )
        lines.extend(
            f"| `{edge['source']}` | `{edge['target']}` | {', '.join(edge['kinds'])} | {edge['count']} |"
            for edge in dependencies
        )
    else:
        lines.append("未发现已解析的模块间依赖。")

    lines.extend(["", "## 关键入口"])
    entrypoints = report.get("entrypoints", [])
    if entrypoints:
        lines.extend(
            [
                "| 路径 | 行号 | 识别依据 |",
                "| --- | ---: | --- |",
            ]
        )
        lines.extend(
            f"| `{entry['path']}` | {entry['line']} | {entry['reason']} |"
            for entry in entrypoints
        )
    else:
        lines.append("未识别到常见项目入口点。")

    lines.extend(["", "## 提示"])
    notices = report.get("notices", [])
    if notices:
        lines.extend(f"- {notice}" for notice in notices)
    else:
        lines.append("- 无。")
    return "\n".join(lines) + "\n"


def render_json(report: dict[str, Any]) -> str:
    """Serialize a repository tour as UTF-8-friendly JSON text."""
    return json.dumps(report, ensure_ascii=False, indent=2) + "\n"


__all__ = ["analyze", "render_json", "render_markdown"]
