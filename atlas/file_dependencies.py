"""Query statically resolved file imports from an Atlas project index."""

from __future__ import annotations

import posixpath
from collections import defaultdict
from pathlib import Path, PureWindowsPath
from typing import Any

from codebase_atlas.indexer import index_project


def analyze_file_dependencies(root: str | Path, file_path: str) -> dict[str, Any]:
    """Return a file's resolved direct imports and files that import it.

    Relations come only from the indexer's ``resolved`` import records. No
    source-text matching is performed to fill gaps in the index.
    """
    requested_path = file_path.replace("\\", "/")
    normalized_path = posixpath.normpath(requested_path).removeprefix("./")
    if (
        not normalized_path
        or normalized_path in {".", ".."}
        or normalized_path.startswith(("/", "../"))
        or PureWindowsPath(file_path).is_absolute()
        or PureWindowsPath(file_path).drive
    ):
        raise ValueError(f"请输入项目内的相对文件路径：{file_path}")

    modules = index_project(root).get("modules", [])
    modules_by_path = {
        posixpath.normpath(str(module.get("path", "")).replace("\\", "/")): module
        for module in modules
    }
    selected = modules_by_path.get(normalized_path)
    if selected is None:
        raise ValueError(f"未找到项目文件：{file_path}。请确认路径相对于项目目录。")

    modules_by_id: dict[str, dict[str, Any]] = {}
    modules_by_id_counts: dict[str, int] = defaultdict(int)
    for module in modules:
        module_id = str(module["id"])
        modules_by_id_counts[module_id] += 1
        modules_by_id[module_id] = module

    dependency_lines: dict[str, set[int]] = defaultdict(set)
    dependent_lines: dict[str, set[int]] = defaultdict(set)
    selected_id = str(selected["id"])
    if modules_by_id_counts[selected_id] > 1:
        raise ValueError(
            f"文件对应的模块标识存在歧义：{normalized_path}。"
            "当前索引无法区分这些文件，未展示依赖关系。"
        )

    ambiguous_relations_omitted = False

    for imported in selected.get("imports", []):
        target_id = imported.get("target")
        if not imported.get("resolved") or target_id not in modules_by_id:
            continue
        if modules_by_id_counts[target_id] > 1:
            ambiguous_relations_omitted = True
            continue
        if target_id != selected_id:
            dependency_lines[target_id].add(imported["line"])

    for module in modules:
        module_id = str(module["id"])
        if module_id == selected_id:
            continue
        for imported in module.get("imports", []):
            if not imported.get("resolved") or imported.get("target") != selected_id:
                continue
            if modules_by_id_counts[module_id] > 1:
                ambiguous_relations_omitted = True
                continue
            dependent_lines[module_id].add(imported["line"])

    def relationships(lines_by_id: dict[str, set[int]]) -> list[dict[str, Any]]:
        return [
            {
                "module": _module_view(modules_by_id[module_id]),
                "lines": sorted(lines),
            }
            for module_id, lines in sorted(
                lines_by_id.items(),
                key=lambda item: modules_by_id[item[0]].get("path", item[0]),
            )
        ]

    return {
        "file": _module_view(selected),
        "dependencies": relationships(dependency_lines),
        "dependents": relationships(dependent_lines),
        "ambiguous_relations_omitted": ambiguous_relations_omitted,
    }


def _module_view(module: dict[str, Any]) -> dict[str, str]:
    path = str(module.get("path", ""))
    language = module.get("language") or ("rust" if path.endswith(".rs") else "python")
    return {"id": str(module["id"]), "path": path, "language": str(language)}


__all__ = ["analyze_file_dependencies"]
