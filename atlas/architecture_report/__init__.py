"""Generate a project overview of languages, frameworks, entry points, and dependencies."""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from codebase_atlas.architecture.graph import build_graph
from codebase_atlas.indexer import SKIP_DIRECTORIES, index_project

from .render import render_html

_LANGUAGES = {
    ".py": "Python",
    ".rs": "Rust",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".java": "Java",
    ".go": "Go",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cs": "C#",
    ".c": "C",
    ".h": "C",
    ".cc": "C++",
    ".cpp": "C++",
    ".hpp": "C++",
    ".swift": "Swift",
    ".kt": "Kotlin",
    ".scala": "Scala",
    ".sh": "Shell",
    ".sql": "SQL",
}
_FRAMEWORK_NAMES = {
    "actix-web": "Actix Web",
    "angular": "Angular",
    "axum": "Axum",
    "django": "Django",
    "express": "Express",
    "fastapi": "FastAPI",
    "flask": "Flask",
    "nestjs": "NestJS",
    "next": "Next.js",
    "nextjs": "Next.js",
    "react": "React",
    "rocket": "Rocket",
    "sqlalchemy": "SQLAlchemy",
    "svelte": "Svelte",
    "vue": "Vue",
}
_IMPORT_PACKAGE_NAMES = {
    "cv2": "opencv-python",
    "pil": "pillow",
    "yaml": "pyyaml",
}


def _normalized_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).casefold()


def _source_uri(root: Path, relative_path: str, line: int) -> str:
    return f"{(root / relative_path).resolve().as_uri()}#L{line}"


def _manifest_line(text: str, name: str) -> int:
    name_pattern = re.compile(
        rf"(?i)(?<![A-Za-z0-9_.-]){re.escape(name)}(?![A-Za-z0-9_.-])"
    )
    for line_number, line in enumerate(text.splitlines(), start=1):
        if name_pattern.search(line):
            return line_number
    return 1


def _requirement_name(value: str) -> tuple[str, str] | None:
    value = value.strip().split(";", 1)[0].strip()
    match = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^]]+\])?\s*(.*)", value)
    if not match:
        return None
    name, version = match.groups()
    return name, version.strip().rstrip(",") or "未指定"


def _read_toml(text: str) -> dict[str, Any]:
    try:
        import tomllib
    except ImportError:
        import tomli as tomllib
    try:
        return tomllib.loads(text)
    except (ValueError, TypeError):
        return {}


def _declared_dependencies(path: Path, root: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    relative_path = path.relative_to(root).as_posix()
    dependencies: list[tuple[str, str]] = []
    if path.name == "requirements.txt":
        for line in text.splitlines():
            requirement = _requirement_name(line.split("#", 1)[0])
            if requirement:
                dependencies.append(requirement)
    elif path.name == "pyproject.toml" or path.name == "Cargo.toml":
        data = _read_toml(text)
        if path.name == "pyproject.toml":
            project = data.get("project", {})
            for requirement_text in project.get("dependencies", []):
                requirement = _requirement_name(requirement_text)
                if requirement:
                    dependencies.append(requirement)
            for group in project.get("optional-dependencies", {}).values():
                for requirement_text in group:
                    requirement = _requirement_name(requirement_text)
                    if requirement:
                        dependencies.append(requirement)
            poetry = data.get("tool", {}).get("poetry", {}).get("dependencies", {})
            for name, specification in poetry.items():
                if name.casefold() == "python":
                    continue
                version = (
                    specification.get("version", "未指定")
                    if isinstance(specification, dict)
                    else specification
                )
                dependencies.append((name, str(version)))
        else:
            for section_name in (
                "dependencies",
                "dev-dependencies",
                "build-dependencies",
            ):
                for name, specification in data.get(section_name, {}).items():
                    version = (
                        specification.get("version", "未指定")
                        if isinstance(specification, dict)
                        else specification
                    )
                    dependencies.append((name, str(version)))
    elif path.name == "package.json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = {}
        for group_name in ("dependencies", "devDependencies", "peerDependencies"):
            dependencies.extend(
                (name, str(version))
                for name, version in data.get(group_name, {}).items()
            )

    entries = []
    for name, version in dependencies:
        line = _manifest_line(text, name)
        entries.append(
            {
                "name": name,
                "version": version,
                "source_path": relative_path,
                "source_line": line,
                "source_uri": _source_uri(root, relative_path, line),
                "used_at": None,
            }
        )
    return entries


def _manifest_paths(root: Path) -> list[Path]:
    names = {"requirements.txt", "pyproject.toml", "Cargo.toml", "package.json"}
    return sorted(
        (
            path
            for path in root.rglob("*")
            if path.is_file()
            and path.name in names
            and not any(
                part in SKIP_DIRECTORIES for part in path.relative_to(root).parts
            )
        ),
        key=lambda path: path.relative_to(root).as_posix(),
    )


def _language_counts(root: Path) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    for path in root.rglob("*"):
        if path.is_file() and not any(
            part in SKIP_DIRECTORIES for part in path.relative_to(root).parts
        ):
            language = _LANGUAGES.get(path.suffix.casefold())
            if language:
                counts[language] += 1
    return [
        {"name": name, "files": count}
        for name, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]


def _external_imports(root: Path, index: dict[str, Any]) -> dict[str, dict[str, Any]]:
    stdlib = getattr(sys, "stdlib_module_names", set())
    rust_stdlib = {"alloc", "core", "std", "proc_macro", "test"}
    known_modules = {module["id"].split(".", 1)[0] for module in index["modules"]}
    imports: dict[str, dict[str, Any]] = {}
    for module in index["modules"]:
        for item in module.get("imports", []):
            imported_module = item.get("module", "")
            top_level = imported_module.split(".", 1)[0]
            if not top_level or item.get("resolved") or top_level in stdlib:
                continue
            if item.get("language") == "rust" and top_level in rust_stdlib:
                continue
            if top_level in known_modules:
                continue
            package_name = _IMPORT_PACKAGE_NAMES.get(top_level.casefold(), top_level)
            key = _normalized_name(package_name)
            usage = {
                "source_path": module["path"],
                "source_line": item.get("line", 1),
            }
            if key not in imports:
                imports[key] = {
                    "name": package_name,
                    "version": "未声明",
                    **usage,
                    "source_uri": _source_uri(
                        root, usage["source_path"], usage["source_line"]
                    ),
                    "used_at": usage,
                }
    return imports


def _entry_files(
    root: Path, modules: list[dict[str, Any]], manifests: list[Path]
) -> list[dict[str, Any]]:
    candidates: dict[str, str] = {}
    entry_names = {
        "__main__.py": "Python 模块执行入口",
        "main.py": "常见应用入口",
        "app.py": "常见应用入口",
        "manage.py": "Django 管理入口",
        "main.rs": "Rust 二进制入口",
        "lib.rs": "Rust 库入口",
        "index.js": "JavaScript 应用入口",
        "index.jsx": "JavaScript 应用入口",
        "index.mjs": "JavaScript 应用入口",
        "index.cjs": "JavaScript 应用入口",
        "index.ts": "TypeScript 应用入口",
        "index.tsx": "TypeScript 应用入口",
        "main.js": "JavaScript 应用入口",
        "main.ts": "TypeScript 应用入口",
        "server.js": "服务端入口",
        "server.ts": "服务端入口",
        "main.go": "Go 应用入口",
    }
    for path in root.rglob("*"):
        relative_path = path.relative_to(root)
        if (
            path.is_file()
            and path.name in entry_names
            and not any(part in SKIP_DIRECTORIES for part in relative_path.parts)
        ):
            relative = relative_path.as_posix()
            candidates[relative] = entry_names[path.name]

    for manifest in manifests:
        relative_manifest = manifest.relative_to(root).as_posix()
        if manifest.name == "package.json":
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                data = {}
            for field in ("main", "module"):
                value = data.get(field)
                if isinstance(value, str):
                    source = (manifest.parent / value).resolve()
                    if source.is_file() and source.is_relative_to(root):
                        path = source.relative_to(root).as_posix()
                        candidates[path] = f"package.json 的 {field} 入口"
        elif manifest.name == "pyproject.toml":
            text = manifest.read_text(encoding="utf-8", errors="replace")
            for line_number, line in enumerate(text.splitlines(), start=1):
                match = re.match(r"\s*[\w.-]+\s*=\s*[\"']([\w.]+):", line)
                if not match:
                    continue
                module_id = match.group(1)
                source = next(
                    (module["path"] for module in modules if module["id"] == module_id),
                    None,
                )
                if source:
                    candidates[source] = (
                        f"{relative_manifest}:{line_number} 中声明的命令入口"
                    )

    return [
        {
            "path": path,
            "line": 1,
            "reason": reason,
            "source_uri": _source_uri(root, path, 1),
        }
        for path, reason in sorted(candidates.items())[:12]
    ]


def _key_files(
    root: Path, index: dict[str, Any], entry_files: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    graph = build_graph(index)
    incoming: Counter[str] = Counter()
    outgoing: Counter[str] = Counter()
    for edge in graph["edges"]:
        outgoing[edge["source"]] += edge["count"]
        incoming[edge["target"]] += edge["count"]
    entries = {item["path"] for item in entry_files}
    ranked = sorted(
        graph["nodes"],
        key=lambda node: (
            -(incoming[node["id"]] + outgoing[node["id"]]),
            node["path"],
        ),
    )
    chosen = []
    for node in ranked:
        if (
            node["path"] in entries
            or (incoming[node["id"]] + outgoing[node["id"]]) == 0
        ):
            continue
        chosen.append(
            {
                "path": node["path"],
                "line": 1,
                "reason": f"与项目内模块存在 {incoming[node['id']] + outgoing[node['id']]} 条依赖关系",
                "source_uri": _source_uri(root, node["path"], 1),
            }
        )
        if len(chosen) == 8:
            break
    return chosen


def analyze(
    project: str | Path, *, index: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Summarize a repository using Atlas's indexed source and project manifests."""
    root = Path(project).expanduser().resolve()
    if index is None:
        index = index_project(root)
    manifests = _manifest_paths(root)
    declared = [
        dependency
        for manifest in manifests
        for dependency in _declared_dependencies(manifest, root)
    ]
    dependencies_by_name = {_normalized_name(item["name"]): item for item in declared}
    for key, imported in _external_imports(root, index).items():
        if key in dependencies_by_name:
            dependencies_by_name[key]["used_at"] = imported["used_at"]
        else:
            dependencies_by_name[key] = imported
    dependencies = sorted(
        dependencies_by_name.values(), key=lambda item: item["name"].casefold()
    )
    framework_sources = {}
    for dependency in dependencies:
        name = dependency["name"].casefold()
        framework = (
            "NestJS"
            if name.startswith("@nestjs/")
            else _FRAMEWORK_NAMES.get(_normalized_name(name))
        )
        if framework:
            framework_sources[framework] = dependency
    languages = _language_counts(root)
    entry_files = _entry_files(root, index["modules"], manifests)
    key_files = _key_files(root, index, entry_files)
    return {
        "project": root.name,
        "root": str(root),
        "languages": languages,
        "frameworks": sorted(framework_sources),
        "framework_sources": framework_sources,
        "dependencies": dependencies,
        "entry_files": entry_files,
        "key_files": key_files,
    }


def generate(project: str | Path, output: str | Path) -> dict[str, Any]:
    """Write an offline architecture overview and return the rendered report data."""
    root = Path(project).expanduser().resolve()
    destination = Path(output).expanduser().resolve()
    report = analyze(root)
    report["output"] = str(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(render_html(report), encoding="utf-8")
    return report


__all__ = ["analyze", "generate", "render_html"]
