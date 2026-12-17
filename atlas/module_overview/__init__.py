"""Summarize indexed files by package and programming language."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any


def _package_name(module: dict[str, Any]) -> str:
    package = module.get("package")
    if package is not None and str(package).strip():
        return str(package).strip()
    name = module.get("name")
    if name is not None and str(name).strip():
        return str(name).strip().split(".", 1)[0]
    return "(未命名模块)"


def _language_name(module: dict[str, Any]) -> str:
    language = module.get("language", "python")
    return (
        str(language).strip()
        if language is not None and str(language).strip()
        else "unknown"
    )


def _sort_key(value: str) -> tuple[str, str]:
    return value.casefold(), value


def analyze(index: dict[str, Any]) -> dict[str, Any]:
    """Count indexed files by package (or top-level name), defaulting to Python."""
    indexed_modules = index.get("modules", [])
    if not isinstance(indexed_modules, list):
        indexed_modules = []

    files_by_package: Counter[str] = Counter()
    languages_by_package: dict[str, Counter[str]] = defaultdict(Counter)
    total_languages: Counter[str] = Counter()
    file_count = 0

    for module in indexed_modules:
        if not isinstance(module, dict):
            continue
        package = _package_name(module)
        language = _language_name(module)
        file_count += 1
        files_by_package[package] += 1
        languages_by_package[package][language] += 1
        total_languages[language] += 1

    languages = [
        {"language": language, "file_count": total_languages[language]}
        for language in sorted(total_languages, key=_sort_key)
    ]
    modules = [
        {
            "package": package,
            "file_count": files_by_package[package],
            "languages": [
                {"language": language, "file_count": count}
                for language, count in sorted(
                    languages_by_package[package].items(),
                    key=lambda item: _sort_key(item[0]),
                )
            ],
        }
        for package in sorted(files_by_package, key=_sort_key)
    ]

    return {
        "file_count": file_count,
        "module_count": len(modules),
        "languages": languages,
        "modules": modules,
    }


def _language_label(language: str) -> str:
    return {
        "python": "Python",
        "rust": "Rust",
        "unknown": "未知语言",
    }.get(language.casefold(), language)


def _markdown_cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def _language_summary(languages: list[dict[str, Any]]) -> str:
    return "、".join(
        f"{_language_label(str(item['language']))} {int(item['file_count'])} 个"
        for item in languages
    )


def render_terminal(report: dict[str, Any]) -> str:
    """Render a concise Simplified Chinese terminal report."""
    languages = report.get("languages", [])
    modules = report.get("modules", [])
    lines = [
        "模块概览",
        f"文件：{int(report.get('file_count', 0))} 个；模块：{int(report.get('module_count', len(modules)))} 个",
        "",
        "语言统计：",
    ]
    if languages:
        for item in languages:
            lines.append(
                f"- {_language_label(str(item['language']))}：{int(item['file_count'])} 个文件"
            )
    else:
        lines.append("- 暂无语言统计。")

    lines.extend(["", "模块统计："])
    if modules:
        for item in modules:
            language_summary = _language_summary(item.get("languages", []))
            suffix = f"（{language_summary}）" if language_summary else ""
            lines.append(
                f"- {item['package']}：{int(item['file_count'])} 个文件{suffix}"
            )
    else:
        lines.append("- 索引中没有模块。")
    return "\n".join(lines) + "\n"


def render_markdown(report: dict[str, Any]) -> str:
    """Render the report as a Simplified Chinese Markdown document."""
    languages = report.get("languages", [])
    modules = report.get("modules", [])
    lines = [
        "# 模块概览",
        "",
        f"- 文件：{int(report.get('file_count', 0))} 个",
        f"- 模块：{int(report.get('module_count', len(modules)))} 个",
        "",
        "## 语言统计",
        "",
        "| 语言 | 文件数 |",
        "| --- | ---: |",
    ]
    if languages:
        lines.extend(
            f"| {_markdown_cell(_language_label(str(item['language'])))} | {int(item['file_count'])} |"
            for item in languages
        )
    else:
        lines.append("| 暂无语言统计 | 0 |")

    lines.extend(
        [
            "",
            "## 模块统计",
            "",
            "| 模块 / 包 | 文件数 | 语言文件数 |",
            "| --- | ---: | --- |",
        ]
    )
    if modules:
        for item in modules:
            language_summary = _language_summary(item.get("languages", [])) or "无"
            lines.append(
                f"| {_markdown_cell(item['package'])} | {int(item['file_count'])} | "
                f"{_markdown_cell(language_summary)} |"
            )
    else:
        lines.append("| 索引中没有模块 | 0 | 无 |")
    return "\n".join(lines) + "\n"


__all__ = ["analyze", "render_markdown", "render_terminal"]
