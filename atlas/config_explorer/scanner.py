from __future__ import annotations

import ast
import json
import re
import tokenize
from collections import defaultdict
from pathlib import Path
from typing import Any

from codebase_atlas import indexer

SKIP_DIRECTORIES = indexer.SKIP_DIRECTORIES


REDACTED = "<redacted>"
SETTING_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
SECRET_NAME = re.compile(
    r"(?:password|passwd|secret|token|api[_-]?key|private[_-]?key|credential|client[_-]?secret|access[_-]?key|auth[_-]?token)",
    re.IGNORECASE,
)
SECRET_VALUE = re.compile(
    r"(?:\bsk-[A-Za-z0-9_-]{12,}\b|\bgh[pousr]_[A-Za-z0-9]{16,}\b|\bAKIA[0-9A-Z]{16}\b|"
    r"\b[a-z][A-Za-z0-9+.-]*://[^/@\s:]+:[^/@\s]+@)"
)
LONG_TOKEN = re.compile(r"^[A-Za-z0-9_./+=-]{32,}$")
ENV_ASSIGNMENT = re.compile(
    r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$"
)
YAML_KEY = re.compile(
    r"^\s*(?:-\s+)?(?:['\"])?([A-Za-z_][A-Za-z0-9_]*)(?:['\"])?\s*:\s*(.*?)\s*$"
)
TOML_KEY = re.compile(
    r"^\s*(?:['\"])?([A-Za-z_][A-Za-z0-9_]*)(?:['\"])?\s*=\s*(.*?)\s*$"
)
TS_ENV_REFERENCE = re.compile(
    r"(?<![\w$.])process\s*(?:\?\.|\.)\s*env\s*"
    r"(?:(?:\?\.|\.)\s*([A-Za-z_$][\w$]*)|\[\s*(['\"])([A-Za-z_$][\w$]*)\2\s*\])"
)


def _source_files(root: Path, suffixes: set[str]) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*")
        if path.is_file()
        and path.suffix.lower() in suffixes
        and not any(part in SKIP_DIRECTORIES for part in path.relative_to(root).parts)
    )


def _inline_comment(line: str, marker: str) -> str:
    position = _comment_position(line, marker)
    return line[position + 1 :].strip() if position is not None else ""


def _comment_position(line: str, marker: str) -> int | None:
    quote: str | None = None
    escaped = False
    for index, character in enumerate(line):
        if escaped:
            escaped = False
        elif character == "\\" and quote:
            escaped = True
        elif character in {"'", '"'}:
            quote = (
                None if quote == character else character if quote is None else quote
            )
        elif character == marker and quote is None:
            return index
    return None


def _comments(lines: list[str], index: int, marker: str = "#") -> str:
    comments: list[str] = []
    start = index - 1
    while start >= 0 and len(comments) < 3 and lines[start].lstrip().startswith(marker):
        comments.insert(0, lines[start].lstrip()[len(marker) :].strip())
        start -= 1
    inline = _inline_comment(lines[index], marker)
    if inline:
        comments.append(inline)
    return "\n".join(comments)


def _strip_value_comment(value: str, marker: str = "#") -> str:
    position = _comment_position(value, marker)
    return value[:position].rstrip() if position is not None else value.strip()


def _literal_value(value: str) -> str | None:
    value = value.strip()
    if not value or value in {"null", "Null", "NULL", "~"}:
        return None
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def _looks_secret(name: str, value: str | None) -> bool:
    if not value:
        return False
    if SECRET_NAME.search(name):
        return True
    return bool(SECRET_VALUE.search(value) or LONG_TOKEN.fullmatch(value))


def _safe_text(text: str, name: str, value: str | None) -> str:
    if value is not None and _looks_secret(name, value):
        text = text.replace(value, REDACTED) if value else text
    return text


def _safe_assignment_source(source: str, name: str, value: str | None) -> str:
    if value is None or not _looks_secret(name, value):
        return _safe_text(source, name, value)
    separator = next(
        (index for index, character in enumerate(source) if character in {"=", ":"}),
        None,
    )
    if separator is None:
        return REDACTED
    comment = _inline_comment(source[separator + 1 :], "#")
    suffix = f" {REDACTED}"
    if comment:
        suffix += f"  # {comment}"
    return f"{source[: separator + 1]}{suffix}"


def _default_value(value: ast.AST | None) -> str | None:
    if isinstance(value, ast.Constant) and value.value is None:
        return "None"
    if isinstance(value, ast.Constant) and isinstance(
        value.value, (str, int, float, bool)
    ):
        return str(value.value)
    return None


def _source_segment(source: str, node: ast.AST) -> str:
    return ast.get_source_segment(source, node) or ast.unparse(node)


def _python_reads(path: Path, relative: str, add_use: Any, add_default: Any) -> None:
    try:
        with tokenize.open(path) as source_file:
            source = source_file.read()
        tree = ast.parse(source, filename=relative)
    except (OSError, SyntaxError, UnicodeError, LookupError):
        return
    lines = source.splitlines()
    os_names: set[str] = set()
    environ_names: set[str] = set()
    getenv_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == "os":
                    os_names.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module == "os":
            for alias in node.names:
                if alias.name == "environ":
                    environ_names.add(alias.asname or alias.name)
                elif alias.name == "getenv":
                    getenv_names.add(alias.asname or alias.name)

    def is_environ(node: ast.AST) -> bool:
        return (isinstance(node, ast.Name) and node.id in environ_names) or (
            isinstance(node, ast.Attribute)
            and node.attr == "environ"
            and isinstance(node.value, ast.Name)
            and node.value.id in os_names
        )

    def setting(node: ast.AST | None) -> str | None:
        return (
            node.value
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and SETTING_NAME.fullmatch(node.value)
            else None
        )

    for node in ast.walk(tree):
        name: str | None = None
        default_node: ast.AST | None = None
        if isinstance(node, ast.Call):
            function = node.func
            is_getenv = isinstance(function, ast.Name) and function.id in getenv_names
            is_getenv = is_getenv or (
                isinstance(function, ast.Attribute)
                and function.attr == "getenv"
                and isinstance(function.value, ast.Name)
                and function.value.id in os_names
            )
            is_mapping_get = (
                isinstance(function, ast.Attribute)
                and function.attr == "get"
                and is_environ(function.value)
            )
            if is_getenv or is_mapping_get:
                key_node = (
                    node.args[0]
                    if node.args
                    else next(
                        (
                            item.value
                            for item in node.keywords
                            if item.arg in {"key", "name"}
                        ),
                        None,
                    )
                )
                name = setting(key_node)
                default_node = (
                    node.args[1]
                    if len(node.args) > 1
                    else next(
                        (item.value for item in node.keywords if item.arg == "default"),
                        None,
                    )
                )
        elif isinstance(node, ast.Subscript) and is_environ(node.value):
            name = setting(node.slice)

        if not name:
            continue
        source_text = _source_segment(source, node)
        comment = _comments(lines, node.lineno - 1)
        default = _default_value(default_node)
        if default is not None:
            safe_default = REDACTED if _looks_secret(name, default) else default
            safe_source = source_text
            if _looks_secret(name, default) and default_node is not None:
                safe_source = safe_source.replace(
                    _source_segment(source, default_node), REDACTED, 1
                )
            add_default(
                name,
                relative,
                node.lineno,
                safe_source,
                safe_default,
                _safe_text(comment, name, default),
            )
            add_use(
                name,
                relative,
                node.lineno,
                "Python",
                safe_source,
                _safe_text(comment, name, default),
                safe_default,
            )
        else:
            add_use(name, relative, node.lineno, "Python", source_text, comment, None)


def _mask_comments(source: str) -> list[bool]:
    """Mark code positions while ignoring TypeScript comments and quoted strings."""
    code = [True] * len(source)
    index = 0
    quote: str | None = None
    line_comment = False
    block_comment = False
    while index < len(source):
        character = source[index]
        following = source[index + 1] if index + 1 < len(source) else ""
        if line_comment:
            code[index] = False
            if character == "\n":
                line_comment = False
        elif block_comment:
            code[index] = False
            if character == "*" and following == "/":
                code[index + 1] = False
                index += 1
                block_comment = False
        elif quote:
            code[index] = False
            if character == "\\":
                if index + 1 < len(source):
                    code[index + 1] = False
                    index += 1
            elif character == quote:
                quote = None
        elif character == "/" and following == "/":
            code[index] = code[index + 1] = False
            index += 1
            line_comment = True
        elif character == "/" and following == "*":
            code[index] = code[index + 1] = False
            index += 1
            block_comment = True
        elif character in {"'", '"', "`"}:
            code[index] = False
            quote = character
        index += 1
    return code


def _typescript_reads(path: Path, relative: str, add_use: Any) -> None:
    source = path.read_text(encoding="utf-8", errors="replace")
    code = _mask_comments(source)
    lines = source.splitlines()
    for match in TS_ENV_REFERENCE.finditer(source):
        if not code[match.start()]:
            continue
        name = match.group(1) or match.group(3)
        if not SETTING_NAME.fullmatch(name):
            continue
        line = source.count("\n", 0, match.start()) + 1
        expression = source[match.start() : match.end()]
        comment = _comments(lines, line - 1, marker="//")
        add_use(name, relative, line, "TypeScript", expression, comment, None)


def _configuration_definitions(root: Path, add_definition: Any) -> None:
    for path in _source_files(root, {".example"}):
        if path.name != ".env.example":
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        relative = path.relative_to(root).as_posix()
        for index, line in enumerate(lines):
            match = ENV_ASSIGNMENT.match(line)
            if not match:
                continue
            name, raw_value = match.groups()
            raw_value = _strip_value_comment(raw_value)
            value = _literal_value(raw_value)
            comment = _comments(lines, index)
            source = line.strip()
            add_definition(name, relative, index + 1, "example", source, value, comment)

    for path in _source_files(root, {".yaml", ".yml", ".toml"}):
        relative = path.relative_to(root).as_posix()
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        pattern = TOML_KEY if path.suffix.lower() == ".toml" else YAML_KEY
        kind = "TOML" if path.suffix.lower() == ".toml" else "YAML"
        for index, line in enumerate(lines):
            match = pattern.match(line)
            if not match:
                continue
            name, raw_value = match.groups()
            value = _literal_value(_strip_value_comment(raw_value))
            add_definition(
                name,
                relative,
                index + 1,
                kind,
                line.strip(),
                value,
                _comments(lines, index),
            )


def _standalone_html(index: dict[str, Any]) -> str:
    web = Path(indexer.__file__).with_name("web")
    document = (web / "index.html").read_text(encoding="utf-8")
    styles = (web / "styles.css").read_text(encoding="utf-8")
    script = (web / "app.js").read_text(encoding="utf-8")
    embedded = json.dumps(index, ensure_ascii=False, separators=(",", ":"))
    for character, escaped in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026")):
        embedded = embedded.replace(character, escaped)
    document = document.replace(
        '<link rel="stylesheet" href="styles.css">', f"<style>{styles}</style>"
    )
    document = document.replace(
        '<script src="app.js" defer></script>',
        f"<script>window.ATLAS_INDEX={embedded};</script><script>{script}</script>",
    )
    return document


def scan(root: str | Path, html_output: str | Path) -> dict[str, Any]:
    """Scan a project and write a self-contained Configuration explorer page."""
    project = Path(root).expanduser().resolve()
    if not project.is_dir():
        raise ValueError(f"project directory does not exist: {project}")

    records: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"name": "", "definitions": [], "uses": []}
    )

    def record(name: str) -> dict[str, Any]:
        item = records[name]
        item["name"] = name
        return item

    def add_definition(
        name: str,
        path: str,
        line: int,
        kind: str,
        source: str,
        value: str | None,
        comment: str,
    ) -> None:
        secret = _looks_secret(name, value)
        item = record(name)
        item["definitions"].append(
            {
                "path": path,
                "line": line,
                "kind": kind,
                "source": _safe_assignment_source(source, name, value),
                "default": REDACTED if secret else value,
                "comment": _safe_text(comment, name, value),
            }
        )

    def add_default(
        name: str, path: str, line: int, source: str, value: str, comment: str
    ) -> None:
        record(name)["definitions"].append(
            {
                "path": path,
                "line": line,
                "kind": "default",
                "source": source,
                "default": value,
                "comment": comment,
            }
        )

    def add_use(
        name: str,
        path: str,
        line: int,
        language: str,
        source: str,
        comment: str,
        default: str | None,
    ) -> None:
        use = {
            "path": path,
            "line": line,
            "language": language,
            "source": source,
            "comment": comment,
        }
        if default is not None:
            use["default"] = default
        record(name)["uses"].append(use)

    _configuration_definitions(project, add_definition)
    for path in _source_files(project, {".py"}):
        _python_reads(path, path.relative_to(project).as_posix(), add_use, add_default)
    for path in _source_files(project, {".ts", ".tsx"}):
        _typescript_reads(path, path.relative_to(project).as_posix(), add_use)

    configurations = sorted(records.values(), key=lambda item: item["name"].casefold())
    for item in configurations:
        item["definitions"].sort(
            key=lambda entry: (entry["path"], entry["line"], entry["kind"])
        )
        item["uses"].sort(
            key=lambda entry: (entry["path"], entry["line"], entry["language"])
        )
    index = {
        "version": 1,
        "root": project.name,
        "name": "Configuration explorer",
        "default_view": "configuration",
        "modules": [],
        "symbols": [],
        "references": [],
        "routes": [],
        "configurations": configurations,
    }
    output = Path(html_output).expanduser()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(_standalone_html(index), encoding="utf-8")
    return index
