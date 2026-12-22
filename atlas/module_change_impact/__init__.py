"""Report downstream module impact for a set of changed files."""

from __future__ import annotations

import json
import os
import posixpath
import tempfile
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from atlas.change_impact import _changed_paths, _git, _index_revision, _resolve_revision
from codebase_atlas import indexer
from codebase_atlas.architecture.graph import build_graph

_LIMITATIONS = [
    "仅基于目标提交或当前工作区中 Python/Rust 的静态解析与已解析模块依赖，报告是静态候选影响，不保证覆盖全部运行时行为。",
    "动态导入、反射、插件、配置、生成代码及未解析依赖可能遗漏；未匹配文件不能据此判定为没有影响。",
    "删除文件不在目标提交依赖图中，单独列出，不推断其删除前的下游影响；重命名按删除和新增分别处理。",
]


def _normalize(value: str) -> str:
    normalized = posixpath.normpath(value.replace("\\", "/"))
    return "" if normalized == "." and not value else normalized


def _paths_to_changed(
    changed_module: str,
    reverse_edges: dict[str, set[str]],
) -> dict[str, list[str]]:
    paths = {changed_module: [changed_module]}
    queue = deque([changed_module])
    while queue:
        current = queue.popleft()
        for dependent in sorted(reverse_edges.get(current, ())):
            if dependent in paths:
                continue
            paths[dependent] = [dependent, *paths[current]]
            queue.append(dependent)
    return paths


def analyze(index: dict[str, Any], changed_files: list[str]) -> dict[str, Any]:
    """Find modules transitively depending on changed paths or module IDs."""
    graph = build_graph(index)
    nodes = {
        str(node["id"]): node
        for node in graph.get("nodes", [])
        if isinstance(node, dict) and node.get("id") is not None
    }
    nodes_by_path: dict[str, list[str]] = defaultdict(list)
    nodes_by_normalized_id: dict[str, list[str]] = defaultdict(list)
    for module_id, node in nodes.items():
        path = node.get("path")
        if path is not None:
            nodes_by_path[_normalize(str(path))].append(module_id)
        nodes_by_normalized_id[_normalize(module_id)].append(module_id)

    normalized_files = sorted({_normalize(str(path)) for path in changed_files})
    changed_ids: set[str] = set()
    unmatched_files: list[str] = []
    for path in normalized_files:
        matches = nodes_by_path.get(path) or nodes_by_normalized_id.get(path)
        if matches:
            changed_ids.update(matches)
        else:
            unmatched_files.append(path)

    changed_modules = [nodes[module_id] for module_id in sorted(changed_ids)]
    reverse_edges: dict[str, set[str]] = defaultdict(set)
    for edge in graph.get("edges", []):
        if not isinstance(edge, dict):
            continue
        source = edge.get("source")
        target = edge.get("target")
        if source in nodes and target in nodes and source != target:
            reverse_edges[target].add(source)

    impacts = []
    for changed_module in sorted(changed_ids):
        paths = _paths_to_changed(changed_module, reverse_edges)
        for module_id, path in paths.items():
            if module_id == changed_module:
                continue
            impacts.append(
                {
                    "module": nodes[module_id],
                    "changed_module": changed_module,
                    "path": path,
                }
            )
    impacts.sort(
        key=lambda impact: (
            impact["module"]["id"],
            impact["changed_module"],
            tuple(impact["path"]),
        )
    )

    return {
        "changed_files": normalized_files,
        "changed_modules": changed_modules,
        "unmatched_files": sorted(unmatched_files),
        "impacts": impacts,
    }


def _working_tree_paths(repo: Path, base: str) -> list[dict[str, str]]:
    result = _git(
        repo,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--no-relative",
        "--name-status",
        "-z",
        base,
        "--",
    )
    fields = result.stdout.decode("utf-8", errors="surrogateescape").split("\0")
    changed = [
        {"status": fields[cursor][0], "path": fields[cursor + 1]}
        for cursor in range(0, len(fields) - 1, 2)
    ]
    changed_paths = {item["path"] for item in changed}
    untracked = _git(repo, "ls-files", "--others", "--exclude-standard", "-z")
    changed.extend(
        {"status": "A", "path": path}
        for path in untracked.stdout.decode("utf-8", errors="surrogateescape").split(
            "\0"
        )
        if path and path not in changed_paths
    )
    return sorted(changed, key=lambda item: item["path"])


def analyze_git(
    repo: str | Path, *, base: str, head: str | None = None
) -> dict[str, Any]:
    """Compare a commit with the worktree or two local commits."""
    project = Path(repo).expanduser().resolve()
    if not project.is_dir():
        raise ValueError(f"仓库目录不存在：{project}")
    try:
        project = Path(
            os.fsdecode(
                _git(project, "rev-parse", "--show-toplevel").stdout
            ).removesuffix("\n")
        ).resolve()
    except ValueError as error:
        raise ValueError(f"无法确定 Git 仓库根目录：{error}") from error
    try:
        base_revision = _resolve_revision(project, base)
    except ValueError as error:
        raise ValueError(f"无法解析 base 修订 {base!r}：{error}") from error
    if head is None:
        files = _working_tree_paths(project, base_revision)
        index = indexer.index_project(project)
        head_revision = None
    else:
        try:
            head_revision = _resolve_revision(project, head)
        except ValueError as error:
            raise ValueError(f"无法解析 head 修订 {head!r}：{error}") from error
        files = sorted(
            _changed_paths(project, base_revision, head_revision),
            key=lambda item: item["path"],
        )
        with tempfile.TemporaryDirectory(
            prefix="atlas-module-impact-", dir=os.environ.get("TMPDIR")
        ) as temporary:
            index = _index_revision(project, head_revision, Path(temporary))
    deleted_files = [item["path"] for item in files if item["status"] == "D"]
    changed_files = [item["path"] for item in files if item["status"] != "D"]
    report = analyze(
        {
            **index,
            "modules": [
                module for module in index["modules"] if not module.get("error")
            ],
        },
        changed_files,
    )
    report.update(
        {
            "repo": str(project),
            "base": base,
            "head": head if head is not None else "当前工作区",
            "base_revision": base_revision,
            "head_revision": head_revision,
            "files": files,
            "changed_files": [item["path"] for item in files],
            "deleted_files": deleted_files,
            "direct_impacts": [
                impact for impact in report["impacts"] if len(impact["path"]) == 2
            ],
            "indirect_impacts": [
                impact for impact in report["impacts"] if len(impact["path"]) > 2
            ],
            "limitations": list(_LIMITATIONS),
        }
    )
    return report


def render_text(report: dict[str, Any]) -> str:
    changed_files = report.get("changed_files", [])
    changed_modules = report.get("changed_modules", [])
    impacts = report.get("impacts", [])
    lines = []
    if report.get("head_revision") is not None:
        lines.append(
            f"提交范围：{report['base']}（{report['base_revision']}） → "
            f"{report['head']}（{report['head_revision']}）"
        )
    elif "base_revision" in report:
        lines.append(
            f"工作区范围：{report['base']}（{report['base_revision']}） → 当前工作区"
        )
    lines.append(f"变更文件（{len(changed_files)}）")
    lines.extend(f"  {path}" for path in changed_files)
    if not changed_files:
        lines.append("  未检测到变更文件。")

    lines.append(f"匹配模块（{len(changed_modules)}）")
    if changed_modules:
        lines.extend(
            f"  {module['id']}（{module.get('path', '路径未知')}）"
            for module in changed_modules
        )
    else:
        lines.append("  未找到与变更文件匹配的模块。")

    unmatched_files = report.get("unmatched_files", [])
    if unmatched_files:
        lines.append(f"未匹配文件（{len(unmatched_files)}）")
        lines.extend(f"  {path}" for path in unmatched_files)

    deleted_files = report.get("deleted_files", [])
    if deleted_files:
        lines.append(f"已删除文件（{len(deleted_files)}，未在目标提交图中映射）")
        lines.extend(f"  {path}" for path in deleted_files)

    for key, label in (
        ("direct_impacts", "直接受影响模块"),
        ("indirect_impacts", "间接受影响模块"),
    ):
        if key in report:
            module_ids = sorted({impact["module"]["id"] for impact in report[key]})
            lines.append(f"{label}（{len(module_ids)}）")
            lines.extend(f"  {module_id}" for module_id in module_ids)

    impacted_modules = {impact["module"]["id"] for impact in impacts}
    lines.append(f"受影响下游模块（{len(impacted_modules)}）")
    if impacts:
        for impact in impacts:
            module = impact["module"]
            path = " → ".join(impact["path"])
            lines.append(
                f"  {module['id']}（{module.get('path', '路径未知')}）："
                f"受变更模块 {impact['changed_module']} 影响；依赖路径：{path}"
            )
    else:
        lines.append("  未发现依赖变更模块的下游模块。")
    if report.get("limitations"):
        lines.append("静态分析边界")
        lines.extend(f"  {limitation}" for limitation in report["limitations"])
    return "\n".join(lines) + "\n"


def render_markdown(report: dict[str, Any]) -> str:
    changed_files = report.get("changed_files", [])
    changed_modules = report.get("changed_modules", [])
    impacts = report.get("impacts", [])
    lines = ["# 模块变更影响", ""]
    if report.get("head_revision") is not None:
        lines.extend(
            [
                (
                    f"提交范围：`{report['base']}`（`{report['base_revision']}`） → "
                    f"`{report['head']}`（`{report['head_revision']}`）"
                ),
                "",
            ]
        )
    elif "base_revision" in report:
        lines.extend(
            [
                f"工作区范围：`{report['base']}`（`{report['base_revision']}`） → 当前工作区",
                "",
            ]
        )
    lines.append(f"## 变更文件（{len(changed_files)}）")
    if changed_files:
        lines.extend(f"- `{path}`" for path in changed_files)
    else:
        lines.append("- 未检测到变更文件。")

    lines.extend(["", f"## 匹配模块（{len(changed_modules)}）"])
    if changed_modules:
        lines.extend(
            f"- `{module['id']}`（`{module.get('path', '路径未知')}`）"
            for module in changed_modules
        )
    else:
        lines.append("- 未找到与变更文件匹配的模块。")

    unmatched_files = report.get("unmatched_files", [])
    if unmatched_files:
        lines.extend(["", f"## 未匹配文件（{len(unmatched_files)}）"])
        lines.extend(f"- `{path}`" for path in unmatched_files)

    deleted_files = report.get("deleted_files", [])
    if deleted_files:
        lines.extend(
            ["", f"## 已删除文件（{len(deleted_files)}，未在目标提交图中映射）"]
        )
        lines.extend(f"- `{path}`" for path in deleted_files)

    for key, label in (
        ("direct_impacts", "直接受影响模块"),
        ("indirect_impacts", "间接受影响模块"),
    ):
        if key in report:
            module_ids = sorted({impact["module"]["id"] for impact in report[key]})
            lines.extend(["", f"## {label}（{len(module_ids)}）"])
            lines.extend(f"- `{module_id}`" for module_id in module_ids)

    impacted_modules = {impact["module"]["id"] for impact in impacts}
    lines.extend(["", f"## 受影响下游模块（{len(impacted_modules)}）"])
    if impacts:
        for impact in impacts:
            module = impact["module"]
            path = " → ".join(f"`{module_id}`" for module_id in impact["path"])
            lines.append(
                f"- `{module['id']}`（`{module.get('path', '路径未知')}`）："
                f"受变更模块 `{impact['changed_module']}` 影响；依赖路径：{path}"
            )
    else:
        lines.append("- 未发现依赖变更模块的下游模块。")
    if report.get("limitations"):
        lines.extend(["", "## 静态分析边界"])
        lines.extend(f"- {limitation}" for limitation in report["limitations"])
    return "\n".join(lines) + "\n"


def render_json(report: dict[str, Any]) -> str:
    """Serialize an impact report as a readable JSON document."""
    return json.dumps(report, ensure_ascii=False, indent=2) + "\n"


__all__ = ["analyze", "analyze_git", "render_json", "render_markdown", "render_text"]
