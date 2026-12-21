"""Compare statically resolved module dependencies across Git revisions."""

from __future__ import annotations

import os
import tempfile
from collections import defaultdict
from pathlib import Path, PurePosixPath
from typing import Any

from atlas.change_impact import _git, _index_revision, _resolve_revision
from codebase_atlas import indexer
from codebase_atlas.architecture.graph import build_graph

_SCHEMA = "codebase-atlas.revision-dependency-diff.v1"
_SUPPORTED_SUFFIXES = {".py", ".rs"}
_SOURCE_SUFFIXES = _SUPPORTED_SUFFIXES | {
    ".bash",
    ".c",
    ".cc",
    ".cjs",
    ".clj",
    ".cljs",
    ".cljc",
    ".cpp",
    ".cs",
    ".csh",
    ".cxx",
    ".dart",
    ".elm",
    ".erl",
    ".ex",
    ".exs",
    ".fs",
    ".fsx",
    ".go",
    ".gradle",
    ".groovy",
    ".h",
    ".hh",
    ".hs",
    ".hpp",
    ".hrl",
    ".hxx",
    ".java",
    ".jl",
    ".js",
    ".jsx",
    ".kt",
    ".kts",
    ".lua",
    ".m",
    ".mjs",
    ".mts",
    ".php",
    ".pl",
    ".pyi",
    ".r",
    ".rb",
    ".scala",
    ".sc",
    ".sh",
    ".swift",
    ".ts",
    ".tsx",
    ".vb",
    ".vue",
    ".zsh",
    ".svelte",
}


def _edge_key(edge: dict[str, Any]) -> tuple[str, str]:
    return str(edge["source"]), str(edge["target"])


def _index_graph(index: dict[str, Any]) -> tuple[dict[str, Any], set[str]]:
    """Build a graph without parser-error nodes and return their module IDs."""
    modules = index.get("modules", [])
    unanalyzed_ids = {
        str(module["id"])
        for module in modules
        if module.get("error") and module.get("id") is not None
    }
    usable_modules = [module for module in modules if not module.get("error")]
    graph = build_graph({**index, "modules": usable_modules})
    nodes = {str(node["id"]): node for node in graph.get("nodes", [])}
    module_by_id = {
        str(module["id"]): module
        for module in usable_modules
        if module.get("id") is not None
    }
    symbol_by_id = {
        str(symbol["id"]): symbol
        for module in usable_modules
        for symbol in module.get("symbols", [])
    }
    symbol_by_id.update(
        {
            str(symbol["id"]): symbol
            for symbol in index.get("symbols", [])
            if symbol.get("module") in module_by_id
        }
    )
    path_to_id = {
        str(module.get("path", "")).replace("\\", "/"): str(module_id)
        for module_id, module in module_by_id.items()
    }
    evidence: dict[tuple[str, str], set[tuple[str, int]]] = defaultdict(set)

    def add_evidence(
        source: object, target: object, path: object, line: object
    ) -> None:
        source_id, target_id = str(source or ""), str(target or "")
        if source_id not in nodes or target_id not in nodes or source_id == target_id:
            return
        try:
            line_number = int(line)
        except (TypeError, ValueError):
            return
        if line_number < 1:
            return
        evidence[(source_id, target_id)].add(
            (str(path or "").replace("\\", "/"), line_number)
        )

    for module_id, module in module_by_id.items():
        for imported in module.get("imports", []):
            if imported.get("resolved"):
                add_evidence(
                    module_id,
                    imported.get("target"),
                    module.get("path"),
                    imported.get("line"),
                )

    references = index.get("references")
    if references is None:
        references = [
            reference
            for module in usable_modules
            for reference in module.get("references", [])
        ]
    for reference in references:
        if not reference.get("resolved") or reference.get("confidence") == "heuristic":
            continue
        caller = symbol_by_id.get(str(reference.get("from", "")))
        callee = symbol_by_id.get(str(reference.get("to", "")))
        source_id = (
            str(caller.get("module"))
            if caller and caller.get("module") is not None
            else path_to_id.get(str(reference.get("path", "")).replace("\\", "/"), "")
        )
        if not callee:
            continue
        add_evidence(
            source_id,
            callee.get("module"),
            reference.get("path"),
            reference.get("line"),
        )

    report_edges: dict[tuple[str, str], dict[str, Any]] = {}
    for edge in graph.get("edges", []):
        source_id, target_id = str(edge["source"]), str(edge["target"])
        source_node, target_node = nodes[source_id], nodes[target_id]
        report_edges[(source_id, target_id)] = {
            "source": {"id": source_id, "path": source_node["path"]},
            "target": {"id": target_id, "path": target_node["path"]},
            "kinds": sorted(edge.get("kinds", [])),
            "evidence": [
                {"path": path, "line": line}
                for path, line in sorted(evidence.get((source_id, target_id), set()))
            ],
        }
    return report_edges, unanalyzed_ids


def _tree_unanalyzed(
    repo: Path,
    revision: str,
    label: str,
    index: dict[str, Any],
) -> list[dict[str, str]]:
    """Inventory parse failures and recognizable sources omitted from indexing."""
    modules_by_path = {
        str(module.get("path", "")).replace("\\", "/"): module
        for module in index.get("modules", [])
    }
    records: dict[tuple[str, str], dict[str, str]] = {}
    for path, module in modules_by_path.items():
        if module.get("error"):
            records[(path, "parse_error")] = {
                "revision": label,
                "path": path,
                "reason": f"parse_error: {module['error']}",
            }

    tree = _git(repo, "ls-tree", "-r", "-z", "--full-tree", revision).stdout
    for entry in tree.split(b"\0"):
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        _, object_type, _object_id = metadata.split()
        relative_name = raw_path.decode("utf-8", errors="surrogateescape")
        relative = PurePosixPath(relative_name)
        if (
            object_type != b"blob"
            or metadata.split()[0] == b"120000"
            or relative.is_absolute()
            or ".." in relative.parts
            or any(part in indexer.SKIP_DIRECTORIES for part in relative.parts)
        ):
            continue
        suffix = relative.suffix.lower()
        if suffix not in _SOURCE_SUFFIXES:
            continue
        if suffix not in _SUPPORTED_SUFFIXES:
            records[(relative_name, "unsupported_language")] = {
                "revision": label,
                "path": relative_name,
                "reason": f"unsupported_language: {suffix}",
            }
        elif relative_name not in modules_by_path:
            records[(relative_name, "not_indexed")] = {
                "revision": label,
                "path": relative_name,
                "reason": "not_indexed: source file is outside Atlas index coverage",
            }
    return sorted(records.values(), key=lambda item: (item["path"], item["reason"]))


def _uncertain_module_ids(
    indexes: tuple[dict[str, Any], ...],
    unanalyzed: list[dict[str, str]],
    parser_error_ids: set[str],
) -> set[str]:
    """Find modules whose edge changes may be hidden by an unindexed source."""
    uncertain_ids = set(parser_error_ids)
    indexed_revisions = dict(zip(("base", "head"), indexes))
    analyzed_ids = {
        label: {
            str(module["id"])
            for module in index.get("modules", [])
            if module.get("id") is not None and not module.get("error")
        }
        for label, index in indexed_revisions.items()
    }
    unsupported_paths = {
        label: {
            item["path"]
            for item in unanalyzed
            if item["revision"] == label
            and item["reason"].startswith("unsupported_language:")
        }
        for label in indexed_revisions
    }
    modules = [module for index in indexes for module in index.get("modules", [])]
    for label, other_label in (("base", "head"), ("head", "base")):
        unindexed_paths = {
            item["path"]
            for item in unanalyzed
            if item["revision"] == label and item["reason"].startswith("not_indexed:")
        }
        unsupported_stems = {
            PurePosixPath(path).with_suffix("").as_posix()
            for path in unsupported_paths[label] - unsupported_paths[other_label]
        }
        for module in modules:
            module_id = module.get("id")
            module_path = str(module.get("path", "")).replace("\\", "/")
            module_stem = PurePosixPath(module_path).with_suffix("").as_posix()
            if (
                module_id is not None
                and str(module_id) not in analyzed_ids[label]
                and (module_path in unindexed_paths or module_stem in unsupported_stems)
            ):
                uncertain_ids.add(str(module_id))
    return uncertain_ids


def _renamed_unanalyzed_module_ids(
    repo: Path,
    base_revision: str,
    head_revision: str,
    base_index: dict[str, Any],
    head_index: dict[str, Any],
    unanalyzed: list[dict[str, str]],
) -> set[str]:
    uncertain_paths = {
        (item["revision"], item["path"])
        for item in unanalyzed
        if item["reason"].startswith(
            ("unsupported_language:", "not_indexed:", "parse_error:")
        )
    }
    if not uncertain_paths:
        return set()

    result = _git(
        repo,
        "diff",
        "--name-status",
        "-z",
        "--find-renames",
        base_revision,
        head_revision,
        "--",
    )
    fields = result.stdout.decode("utf-8", errors="surrogateescape").split("\0")
    modules_by_path = {
        "base": {
            str(module.get("path", "")).replace("\\", "/"): str(module["id"])
            for module in base_index.get("modules", [])
            if module.get("id") is not None
        },
        "head": {
            str(module.get("path", "")).replace("\\", "/"): str(module["id"])
            for module in head_index.get("modules", [])
            if module.get("id") is not None
        },
    }
    analyzed_ids = {
        label: {
            str(module["id"])
            for module in index.get("modules", [])
            if module.get("id") is not None and not module.get("error")
        }
        for label, index in (("base", base_index), ("head", head_index))
    }
    uncertain_ids: set[str] = set()
    position = 0
    while position < len(fields) and fields[position]:
        status = fields[position]
        position += 1
        if status.startswith("R") and position + 1 < len(fields):
            old_path, new_path = fields[position : position + 2]
            position += 2
            if ("base", old_path) not in uncertain_paths and (
                "head",
                new_path,
            ) not in uncertain_paths:
                continue
            for revision, path, other_revision in (
                ("base", old_path, "head"),
                ("head", new_path, "base"),
            ):
                module_id = modules_by_path[revision].get(path)
                if (
                    module_id is not None
                    and module_id not in analyzed_ids[other_revision]
                ):
                    uncertain_ids.add(module_id)
        else:
            position += 1
    return uncertain_ids


def analyze_git(repo: str | Path, *, base: str, head: str = "HEAD") -> dict[str, Any]:
    """Compare resolved module edges in two local Git commit trees."""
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
    try:
        head_revision = _resolve_revision(project, head)
    except ValueError as error:
        raise ValueError(f"无法解析 head 修订 {head!r}：{error}") from error

    with tempfile.TemporaryDirectory(
        prefix="atlas-revision-dependency-diff-", dir=os.environ.get("TMPDIR")
    ) as temporary:
        parent = Path(temporary)
        base_index = _index_revision(project, base_revision, parent / "base")
        head_index = _index_revision(project, head_revision, parent / "head")
        base_edges, base_unanalyzed_ids = _index_graph(base_index)
        head_edges, head_unanalyzed_ids = _index_graph(head_index)
        unanalyzed = [
            *_tree_unanalyzed(project, base_revision, "base", base_index),
            *_tree_unanalyzed(project, head_revision, "head", head_index),
        ]

    uncertain_ids = _uncertain_module_ids(
        (base_index, head_index),
        unanalyzed,
        base_unanalyzed_ids | head_unanalyzed_ids,
    )
    uncertain_ids.update(
        _renamed_unanalyzed_module_ids(
            project,
            base_revision,
            head_revision,
            base_index,
            head_index,
            unanalyzed,
        )
    )
    added = [
        head_edges[key]
        for key in sorted(head_edges.keys() - base_edges.keys())
        if not (set(key) & uncertain_ids)
    ]
    removed = [
        base_edges[key]
        for key in sorted(base_edges.keys() - head_edges.keys())
        if not (set(key) & uncertain_ids)
    ]
    unanalyzed.sort(key=lambda item: (item["revision"], item["path"], item["reason"]))
    return {
        "schema": _SCHEMA,
        "repo": str(project),
        "base": base,
        "head": head,
        "base_revision": base_revision,
        "head_revision": head_revision,
        "added": added,
        "removed": removed,
        "unanalyzed": unanalyzed,
    }


def _edge_text(edge: dict[str, Any], *, markdown: bool = False) -> list[str]:
    source, target = edge["source"], edge["target"]
    if markdown:
        lines = [
            (
                f"- `{source['id']}`（`{source['path']}`） → "
                f"`{target['id']}`（`{target['path']}`）；类型：{', '.join(edge['kinds']) or '未知'}"
            )
        ]
        if edge.get("evidence"):
            lines.extend(
                f"  - 证据：`{item['path']}:{item['line']}`"
                for item in edge["evidence"]
            )
        else:
            lines.append("  - 证据：无可用源码行")
        return lines
    lines = [
        (
            f"  {source['id']}（{source['path']}） → "
            f"{target['id']}（{target['path']}）；类型：{', '.join(edge['kinds']) or '未知'}"
        )
    ]
    if edge.get("evidence"):
        lines.extend(
            f"    证据：{item['path']}:{item['line']}" for item in edge["evidence"]
        )
    else:
        lines.append("    证据：无可用源码行")
    return lines


def render_text(report: dict[str, Any]) -> str:
    """Render a concise Chinese terminal report."""
    lines = [
        "Git 版本依赖边差异",
        f"仓库：{report.get('repo', '')}",
        (
            f"比较：{report.get('base', '')}（{report.get('base_revision', '')}） → "
            f"{report.get('head', '')}（{report.get('head_revision', '')}）"
        ),
    ]
    for key, label in (("added", "新增依赖边"), ("removed", "移除依赖边")):
        edges = report.get(key, [])
        lines.append(f"{label}（{len(edges)}）")
        if edges:
            for edge in edges:
                lines.extend(_edge_text(edge))
        else:
            lines.append("  无。")
    unanalyzed = report.get("unanalyzed", [])
    lines.append(f"未分析文件（{len(unanalyzed)}）")
    if unanalyzed:
        lines.extend(
            f"  [{item['revision']}] {item['path']}：{item['reason']}"
            for item in unanalyzed
        )
    else:
        lines.append("  无。")
    return "\n".join(lines) + "\n"


def render_markdown(report: dict[str, Any]) -> str:
    """Render a deterministic Markdown dependency-diff report."""
    lines = [
        "# Git 版本依赖边差异",
        "",
        f"仓库：`{report.get('repo', '')}`",
        (
            f"比较：`{report.get('base', '')}`（`{report.get('base_revision', '')}`） → "
            f"`{report.get('head', '')}`（`{report.get('head_revision', '')}`）"
        ),
    ]
    for key, label in (("added", "新增依赖边"), ("removed", "移除依赖边")):
        edges = report.get(key, [])
        lines.extend(["", f"## {label}（{len(edges)}）"])
        if edges:
            for edge in edges:
                lines.extend(_edge_text(edge, markdown=True))
        else:
            lines.append("- 无。")
    unanalyzed = report.get("unanalyzed", [])
    lines.extend(["", f"## 未分析文件（{len(unanalyzed)}）"])
    if unanalyzed:
        lines.extend(
            f"- `{item['revision']}`：`{item['path']}` — {item['reason']}"
            for item in unanalyzed
        )
    else:
        lines.append("- 无。")
    return "\n".join(lines) + "\n"


__all__ = ["analyze_git", "render_markdown", "render_text"]
