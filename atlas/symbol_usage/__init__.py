"""Query symbol references and render a Markdown usage report."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from codebase_atlas.indexer import _read_atlas_index


def _symbol_names(symbol: dict[str, Any]) -> set[str]:
    module = str(symbol.get("module", ""))
    qualname = str(symbol.get("qualname", symbol.get("name", "")))
    name = str(symbol.get("name", ""))
    return {
        str(symbol.get("id", "")),
        name,
        qualname,
        f"{module}.{qualname}" if module else qualname,
    }


def _find_symbol(data: dict[str, Any], query: str) -> dict[str, Any]:
    symbols = data.get("symbols")
    if not isinstance(symbols, list):
        symbols = [
            symbol
            for module in data.get("modules", [])
            if isinstance(module, dict)
            for symbol in module.get("symbols", [])
        ]

    matches = [
        symbol
        for symbol in symbols
        if isinstance(symbol, dict) and query in _symbol_names(symbol)
    ]
    if not matches:
        raise ValueError(f"未找到符号：{query}（项目：{data.get('root', '未知')}）")
    if len(matches) > 1:
        choices = "、".join(
            f"{item.get('module', '')}.{item.get('qualname', item.get('name', ''))}"
            f"（{item.get('path', '?')}:{item.get('lineno', '?')}）"
            for item in matches[:8]
        )
        raise ValueError(f"符号名 {query!r} 有歧义，请使用限定名或符号 ID：{choices}")
    return matches[0]


def _language_label(language: object) -> str:
    normalized = str(language or "").lower()
    return {"python": "Python", "rust": "Rust"}.get(normalized, "未知")


def _source_language(path: object, language: object = None) -> str:
    detected = language or {
        ".py": "python",
        ".pyi": "python",
        ".rs": "rust",
    }.get(Path(str(path or "")).suffix.lower())
    return _language_label(detected)


def _symbol_summary(symbol: dict[str, Any] | None) -> dict[str, Any] | None:
    if symbol is None:
        return None
    return {
        "id": symbol.get("id"),
        "name": symbol.get("name"),
        "qualname": symbol.get("qualname"),
        "module": symbol.get("module"),
        "kind": symbol.get("kind"),
        "path": symbol.get("path"),
        "line": symbol.get("lineno"),
        "language": _source_language(symbol.get("path"), symbol.get("language")),
    }


def _reference_matches_name(reference: dict[str, Any], target: dict[str, Any]) -> bool:
    reference_name = str(reference.get("target", ""))
    names = _symbol_names(target)
    final_name = reference_name.rsplit(".", 1)[-1]
    return reference_name in names or final_name == str(target.get("name", ""))


def _reference_usage(
    reference: dict[str, Any],
    symbols_by_id: dict[str, dict[str, Any]],
    *,
    matched_by_name: bool,
) -> dict[str, Any]:
    resolved = bool(reference.get("resolved"))
    confidence = str(
        reference.get("confidence") or ("static" if resolved else "unresolved")
    )
    source = (
        reference.get("call_source")
        or reference.get("source")
        or reference.get("target")
        or ""
    )
    return {
        "kind": str(reference.get("kind", "reference")),
        "confidence": confidence,
        "resolved": resolved,
        "match": "name" if matched_by_name else "id",
        "path": str(reference.get("path", "")),
        "line": int(reference.get("line") or 1),
        "language": _source_language(reference.get("path")),
        "target": str(reference.get("target", "")),
        "source": str(source),
        "from": _symbol_summary(symbols_by_id.get(str(reference.get("from"))))
        if reference.get("from")
        else None,
    }


def _import_statement(imported: dict[str, Any]) -> str:
    module = str(imported.get("module", ""))
    name = imported.get("name")
    alias = imported.get("alias")
    if name:
        statement = f"from {module} import {name}"
    else:
        statement = f"import {module}"
    if alias:
        statement += f" as {alias}"
    return statement


def analyze(symbol: str, *, index_path: str | Path) -> dict[str, Any]:
    """Find indexed references and imports that point to ``symbol``.

    ``index_path`` accepts an Atlas output directory or its ``index.json`` file.
    Exact symbol names, qualified names, and symbol IDs are accepted.
    """
    _, _, data = _read_atlas_index(index_path)
    target = _find_symbol(data, symbol)
    target_id = str(target.get("id", ""))
    target_names = _symbol_names(target)

    symbols = data.get("symbols", [])
    if not isinstance(symbols, list):
        symbols = [
            item
            for module in data.get("modules", [])
            if isinstance(module, dict)
            for item in module.get("symbols", [])
        ]
    symbols_by_id = {
        str(item["id"]): item
        for item in symbols
        if isinstance(item, dict) and item.get("id") is not None
    }

    references = data.get("references")
    if not isinstance(references, list):
        references = [
            reference
            for module in data.get("modules", [])
            if isinstance(module, dict)
            for reference in module.get("references", [])
        ]

    symbol_references = (
        [
            reference
            for reference in data.get("symbol_references", [])
            if isinstance(reference, dict)
        ]
        if isinstance(data.get("symbol_references"), list)
        else []
    )
    symbol_references.extend(
        reference
        for module in data.get("modules", [])
        if isinstance(module, dict)
        and isinstance(module.get("symbol_references"), list)
        for reference in module["symbol_references"]
        if isinstance(reference, dict)
    )
    unique_symbol_references = []
    seen_symbol_references: set[tuple[str, ...]] = set()
    for reference in symbol_references:
        identity = tuple(
            str(reference.get(field, ""))
            for field in ("from", "to", "kind", "path", "line", "target")
        )
        if identity in seen_symbol_references:
            continue
        seen_symbol_references.add(identity)
        unique_symbol_references.append(reference)

    usages: list[dict[str, Any]] = []
    for reference in [*references, *unique_symbol_references]:
        if not isinstance(reference, dict):
            continue
        if reference.get("resolved") and reference.get("to") == target_id:
            usages.append(
                _reference_usage(reference, symbols_by_id, matched_by_name=False)
            )
        elif not reference.get("resolved") and _reference_matches_name(
            reference, target
        ):
            usages.append(
                _reference_usage(reference, symbols_by_id, matched_by_name=True)
            )

    for module in data.get("modules", []):
        if not isinstance(module, dict):
            continue
        for imported in module.get("imports", []):
            if not isinstance(imported, dict):
                continue
            resolved = imported.get("symbol") == target_id
            imported_name = str(imported.get("name") or "")
            same_name = imported_name in target_names or imported_name.rsplit(".", 1)[
                -1
            ] == str(target.get("name", ""))
            same_module = imported.get("module") == target.get("module")
            if not resolved and not (same_name and same_module):
                continue
            confidence = str(
                imported.get("confidence") or ("static" if resolved else "unresolved")
            )
            usages.append(
                {
                    "kind": "import",
                    "confidence": confidence,
                    "resolved": resolved,
                    "match": "id" if resolved else "name",
                    "path": str(module.get("path", "")),
                    "line": int(imported.get("line") or 1),
                    "language": _source_language(
                        module.get("path"), module.get("language")
                    ),
                    "target": _import_statement(imported),
                    "source": _import_statement(imported),
                    "from": None,
                }
            )

    usages.sort(
        key=lambda item: (
            item["path"],
            item["line"],
            item["kind"],
            (item["from"] or {}).get("id", ""),
            item["target"],
        )
    )
    return {
        "project": data.get("root", ""),
        "symbol": _symbol_summary(target),
        "usages": usages,
    }


def _code_span(value: object) -> str:
    text = str(value or "").replace("\n", " ").replace("\r", " ")
    longest_run = max(
        (len(part) for part in text.split(" ") if part and set(part) == {"`"}),
        default=0,
    )
    delimiter = "`" * (longest_run + 1)
    padding = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{delimiter}{padding}{text}{padding}{delimiter}"


def render_markdown(report: dict[str, Any]) -> str:
    """Render a symbol usage report as Markdown."""
    symbol = report.get("symbol") or {}
    label = (
        symbol.get("qualname") or symbol.get("name") or symbol.get("id") or "未知符号"
    )
    definition_location = f"{symbol.get('path', '')}:{symbol.get('line', '')}"
    lines = [
        f"# 符号引用报告：{label}",
        "",
        f"项目：{_code_span(report.get('project', ''))}",
        f"符号 ID：{_code_span(symbol.get('id', ''))}",
        f"定义位置：{_code_span(definition_location)}（语言：{symbol.get('language', '未知')}）",
        "",
        "## 引用位置",
        "",
    ]
    usages = report.get("usages", [])
    if not usages:
        lines.append(f"未找到符号 {_code_span(label)} 的引用或导入。")
        return "\n".join(lines) + "\n"

    for usage in usages:
        owner = usage.get("from")
        owner_name = (
            f"{owner.get('module', '')}.{owner.get('qualname', owner.get('name', ''))}"
            if owner
            else "模块导入"
        )
        relation = "名称匹配" if usage.get("match") == "name" else "已解析"
        location = f"{usage.get('path', '')}:{usage.get('line', '')}"
        lines.append(
            f"- **{usage.get('kind', 'reference')}**（{relation}，置信度："
            f"{usage.get('confidence', 'unknown')}），引用方 {_code_span(owner_name)}，"
            f"位置 {_code_span(location)}（语言：{usage.get('language', '未知')}），"
            f"目标 {_code_span(usage.get('target', ''))}"
        )
        source = str(usage.get("source", "")).strip()
        if source and source != usage.get("target"):
            lines.append(f"  源码 {_code_span(source)}")
    return "\n".join(lines) + "\n"
