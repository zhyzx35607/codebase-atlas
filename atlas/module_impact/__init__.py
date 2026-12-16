"""Find modules with direct dependencies on a selected module."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from atlas.module_graph import direct_dependencies
from codebase_atlas.architecture.graph import build_graph
from codebase_atlas.indexer import index_project


def _line_number(value: object) -> int | None:
    return value if type(value) is int and value > 0 else None


def _import_source(imported: dict[str, Any]) -> str:
    module = str(imported.get("module") or "")
    name = imported.get("name")
    alias = imported.get("alias")
    language = imported.get("language")

    if language == "rust":
        path = module.replace(".", "::")
        if name:
            path = f"{path}::{name}"
        else:
            path += "::*"
        source = f"use {path}"
    elif imported.get("statement") == "from" and name:
        source = f"from {module} import {name}"
    else:
        source = f"import {module}"

    if alias and alias != name and alias != module:
        source += f" as {alias}"
    return source


def _reference_record(
    kind: str, path: object, line: object, source: object
) -> dict[str, Any] | None:
    line_number = _line_number(line)
    if line_number is None or not isinstance(path, str) or not path:
        return None
    return {
        "kind": kind,
        "path": path,
        "line": line_number,
        "source": str(source or ""),
    }


def analyze(root: str | Path, selector: str) -> dict[str, Any]:
    """Return the selected module and its direct, statically resolved dependents."""
    index = index_project(root)
    graph = build_graph(index)
    target = direct_dependencies(graph, selector)["module"]
    nodes = {node["id"]: node for node in graph.get("nodes", [])}
    incoming_sources = {
        edge["source"]
        for edge in graph.get("edges", [])
        if edge.get("target") == target["id"] and edge.get("source") in nodes
    }

    modules_by_id = {
        module["id"]: module
        for module in index.get("modules", [])
        if isinstance(module, dict) and module.get("id") in nodes
    }
    evidence: dict[str, dict[tuple[str, int, str, str], dict[str, Any]]] = {
        source_id: {} for source_id in incoming_sources
    }

    for source_id, module in modules_by_id.items():
        if source_id not in evidence or source_id == target["id"]:
            continue
        source_path = nodes[source_id].get("path", "")
        for imported in module.get("imports", []):
            if not isinstance(imported, dict):
                continue
            if not imported.get("resolved") or imported.get("target") != target["id"]:
                continue
            record = _reference_record(
                "import",
                source_path,
                imported.get("line"),
                _import_source(imported),
            )
            if record is not None:
                identity = (
                    record["path"],
                    record["line"],
                    record["kind"],
                    record["source"],
                )
                evidence[source_id][identity] = record

    symbols = {
        symbol["id"]: symbol
        for module in modules_by_id.values()
        for symbol in module.get("symbols", [])
        if isinstance(symbol, dict) and symbol.get("id") is not None
    }
    symbols.update(
        {
            symbol["id"]: symbol
            for symbol in index.get("symbols", [])
            if isinstance(symbol, dict) and symbol.get("id") is not None
        }
    )
    references = index.get("references")
    if not isinstance(references, list):
        references = [
            reference
            for module in modules_by_id.values()
            for reference in module.get("references", [])
        ]

    for reference in references:
        if not isinstance(reference, dict):
            continue
        if (
            reference.get("kind") != "call"
            or not reference.get("resolved")
            or reference.get("confidence") == "heuristic"
        ):
            continue
        caller = symbols.get(reference.get("from"))
        callee = symbols.get(reference.get("to"))
        if caller is None or callee is None:
            continue
        source_id = caller.get("module")
        target_id = callee.get("module")
        if (
            target_id != target["id"]
            or source_id == target_id
            or source_id not in evidence
        ):
            continue
        record = _reference_record(
            "call",
            reference.get("path") or caller.get("path") or nodes[source_id].get("path"),
            reference.get("line"),
            reference.get("call_source") or reference.get("source"),
        )
        if record is not None:
            identity = (
                record["path"],
                record["line"],
                record["kind"],
                record["source"],
            )
            evidence[source_id][identity] = record

    dependents = []
    for source_id in sorted(incoming_sources):
        references_for_module = sorted(
            evidence[source_id].values(),
            key=lambda item: (
                item["path"],
                item["line"],
                item["kind"],
                item["source"],
            ),
        )
        if references_for_module:
            dependents.append(
                {
                    "module": nodes[source_id],
                    "references": references_for_module,
                }
            )

    return {"module": target, "dependents": dependents}


def render_text(report: dict[str, Any]) -> str:
    module = report["module"]
    dependents = report["dependents"]
    lines = [f"模块影响：{module['id']}（{module.get('path', '路径未知')}）", ""]
    if not dependents:
        lines.append("暂无依赖该模块的直接模块（无已解析的项目内直接关系）。")
        return "\n".join(lines) + "\n"

    lines.append(f"直接依赖方（{len(dependents)}）：")
    for dependent in dependents:
        node = dependent["module"]
        references = dependent["references"]
        kinds = sorted({item["kind"] for item in references})
        kind_names = "、".join("导入" if kind == "import" else "调用" for kind in kinds)
        lines.append(
            f"  {node['id']}（{node.get('path', '路径未知')}；"
            f"{kind_names}，{len(references)} 处）"
        )
        for reference in references:
            description = "导入" if reference["kind"] == "import" else "调用"
            source = f"；{reference['source']}" if reference["source"] else ""
            lines.append(
                f"    - {description}：{reference['path']}:{reference['line']}{source}"
            )
    return "\n".join(lines) + "\n"


def render_markdown(report: dict[str, Any]) -> str:
    module = report["module"]
    dependents = report["dependents"]
    lines = [
        f"# 模块影响：`{module['id']}`",
        "",
        f"- 目标路径：`{module.get('path', '路径未知')}`",
        "",
        "## 直接依赖方",
    ]
    if not dependents:
        lines.append("- 暂无依赖该模块的直接模块（无已解析的项目内直接关系）。")
        return "\n".join(lines) + "\n"

    for dependent in dependents:
        node = dependent["module"]
        lines.append(f"- [ ] `{node['id']}` (`{node.get('path', '路径未知')}`)")
        for reference in dependent["references"]:
            description = "导入" if reference["kind"] == "import" else "调用"
            source = f" — `{reference['source']}`" if reference["source"] else ""
            lines.append(
                f"  - {description}：`{reference['path']}:{reference['line']}`{source}"
            )
    return "\n".join(lines) + "\n"


__all__ = ["analyze", "render_markdown", "render_text"]
