"""Build a directory-oriented guide to an indexed project."""

from __future__ import annotations

import ast
import json
import tokenize
from collections import defaultdict
from pathlib import Path
from typing import Any

from atlas.architecture_report import analyze as analyze_architecture_report
from codebase_atlas.indexer import index_project

_SCHEMA = "codebase-atlas.module-guide.v1"
_LANGUAGE_NAMES = {"python": "Python", "rust": "Rust"}


def _module_docstring(path: Path, language: str) -> str | None:
    try:
        if language == "python":
            with tokenize.open(path) as source_file:
                tree = ast.parse(source_file.read(), filename=str(path))
            return ast.get_docstring(tree, clean=True)
        if language == "rust":
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            doc_lines = []
            for line in lines:
                stripped = line.strip()
                if stripped.startswith("//!"):
                    doc_lines.append(stripped[3:].strip())
                elif stripped and not stripped.startswith("//"):
                    break
            return " ".join(line for line in doc_lines if line) or None
    except (OSError, SyntaxError, UnicodeError, LookupError):
        return None
    return None


def _readme_purpose(directory: Path) -> str | None:
    for name in ("README.md", "Readme.md", "readme.md"):
        readme = directory / name
        if not readme.is_file():
            continue
        try:
            lines = readme.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        paragraph = []
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                if paragraph:
                    break
                continue
            paragraph.append(stripped)
        if paragraph:
            return " ".join(paragraph)
    return None


def _purpose(root: Path, directory_path: str, modules: list[dict[str, Any]]) -> str:
    directory = root if directory_path == "." else root / directory_path
    readme = _readme_purpose(directory)
    if readme:
        return readme

    ordered_modules = sorted(
        modules,
        key=lambda module: (
            Path(module["path"]).name not in {"__init__.py", "lib.rs", "mod.rs"},
            module["path"],
        ),
    )
    for module in ordered_modules:
        language = str(module.get("language") or "")
        if not language:
            language = "python" if Path(module["path"]).suffix == ".py" else "rust"
        description = _module_docstring(root / module["path"], language)
        if description:
            return description

    return f"包含 {len(modules)} 个可索引源文件；未找到目录说明或模块文档字符串。"


def _file_symbols(module: dict[str, Any]) -> list[str]:
    names = []
    seen = set()
    for symbol in module.get("symbols", []):
        name = str(symbol.get("qualname") or symbol.get("name") or "")
        if not name or "." in name or name in seen:
            continue
        seen.add(name)
        names.append(name)
    return names[:12]


def _primary_reason(
    module: dict[str, Any],
    entry_files: dict[str, dict[str, Any]],
    key_paths: set[str],
) -> str:
    path = module["path"]
    basename = Path(path).name
    if path in entry_files:
        return entry_files[path]["reason"]
    if path in key_paths:
        return "架构报告标记的关键文件"
    if basename in {"__init__.py", "lib.rs", "mod.rs"}:
        return "目录模块声明或初始化文件"
    if len(module.get("symbols", [])) >= 3:
        return "包含较多符号定义"
    return "目录中的源文件"


def analyze(project: str | Path) -> dict[str, Any]:
    """Summarize source modules by directory, likely purpose, and entry files."""
    root = Path(project).expanduser().resolve()
    index = index_project(root)
    modules = index.get("modules", [])
    architecture = analyze_architecture_report(root, index=index)
    entries = architecture["entry_files"]
    entries_by_path = {entry["path"]: entry for entry in entries}
    key_paths = {item["path"] for item in architecture["key_files"]}

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for module in modules:
        relative_path = Path(module["path"])
        directory = relative_path.parent.as_posix() or "."
        grouped[directory].append(module)

    directories = []
    for directory_path, directory_modules in sorted(grouped.items()):
        directory_modules.sort(key=lambda module: module["path"])
        files = []
        for module in directory_modules:
            language = str(module.get("language") or "")
            if not language:
                language = "python" if Path(module["path"]).suffix == ".py" else "rust"
            files.append(
                {
                    "id": module["id"],
                    "path": module["path"],
                    "language": _LANGUAGE_NAMES.get(language, language.title()),
                    "symbols": _file_symbols(module),
                }
            )
        primary_files = [
            {
                "path": module["path"],
                "reason": _primary_reason(module, entries_by_path, key_paths),
            }
            for module in sorted(
                directory_modules,
                key=lambda module: (
                    0
                    if module["path"] in entries_by_path
                    else 1
                    if module["path"] in key_paths
                    else 2,
                    -len(module.get("symbols", [])),
                    module["path"],
                ),
            )[:3]
        ]
        entry_locations = [
            {
                "path": entry["path"],
                "line": entry["line"],
                "reason": entry["reason"],
            }
            for entry in entries
            if (Path(entry["path"]).parent.as_posix() or ".") == directory_path
        ]
        directories.append(
            {
                "path": directory_path,
                "purpose": _purpose(root, directory_path, directory_modules),
                "primary_files": primary_files,
                "files": files,
                "entry_locations": entry_locations,
            }
        )

    notices = []
    if not modules:
        notices.append("未发现可索引的源码模块。")
    if not entries:
        notices.append("未识别到常见项目入口点。")
    return {
        "schema": _SCHEMA,
        "project": root.name,
        "directories": directories,
        "notices": notices,
    }


def render_markdown(report: dict[str, Any]) -> str:
    """Render a project module guide as Markdown."""
    lines = [f"# {report.get('project', 'Project')} 模块导览", ""]
    directories = report.get("directories", [])
    if not directories:
        lines.append("暂无可展示的目录或模块。")
    for directory in directories:
        lines.extend(
            [f"## `{directory['path']}`", "", f"**用途：** {directory['purpose']}", ""]
        )
        primary_files = directory.get("primary_files", [])
        lines.append("**主要文件：**")
        if primary_files:
            lines.extend(
                f"- `{item['path']}` — {item['reason']}" for item in primary_files
            )
        else:
            lines.append("- 无。")
        lines.extend(["", "**模块文件：**"])
        for module in directory.get("files", []):
            symbols = (
                f"；定义：{', '.join(module['symbols'])}" if module["symbols"] else ""
            )
            lines.append(
                f"- `{module['path']}`（{module['language']}，模块 `{module['id']}`{symbols}）"
            )
        entry_locations = directory.get("entry_locations", [])
        if entry_locations:
            lines.extend(["", "**入口位置：**"])
            lines.extend(
                f"- `{entry['path']}:{entry['line']}` — {entry['reason']}"
                for entry in entry_locations
            )
        lines.append("")
    notices = report.get("notices", [])
    if notices:
        lines.extend(["## 提示", "", *(f"- {notice}" for notice in notices), ""])
    return "\n".join(lines).rstrip() + "\n"


def render_json(report: dict[str, Any]) -> str:
    """Serialize a project module guide as UTF-8-friendly JSON text."""
    return json.dumps(report, ensure_ascii=False, indent=2) + "\n"


__all__ = ["analyze", "render_json", "render_markdown"]
