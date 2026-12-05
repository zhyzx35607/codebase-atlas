from __future__ import annotations

import ast
import io
import json
import os
import re
import shutil
import subprocess
import tokenize
from collections import defaultdict
from pathlib import Path
from typing import Any

from atlas.http_routes import extract_routes

SKIP_DIRECTORIES = {
    ".git",
    ".hg",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "venv",
}


def _module_name(relative_path: Path, root_name: str) -> str:
    parts = list(relative_path.with_suffix("").parts)
    if parts and parts[0] == "src":
        parts.pop(0)
    if parts and parts[-1] == "__init__":
        parts.pop()
    if not parts:
        parts = [root_name]
    return ".".join(parts)


def _source_for(node: ast.AST, lines: list[str]) -> str:
    start = getattr(node, "lineno", 1)
    end = getattr(node, "end_lineno", start)
    return "".join(lines[start - 1 : end])


def _parent_scope(scope: str | None) -> str | None:
    if not scope or "." not in scope:
        return None
    return scope.rsplit(".", 1)[0]


class _SymbolCollector(ast.NodeVisitor):
    def __init__(self, module_name: str, path: str, source_lines: list[str]) -> None:
        self.module_name = module_name
        self.path = path
        self.source_lines = source_lines
        self.scope: list[str] = []
        self.function_depth = 0
        self.symbols: list[dict[str, Any]] = []
        self.node_ids: dict[int, str] = {}

    def _add(self, node: ast.AST, name: str, kind: str) -> str:
        qualname = ".".join([*self.scope, name])
        line = getattr(node, "lineno", 1)
        symbol_id = f"{self.module_name}:{qualname}@{line}"
        self.symbols.append(
            {
                "id": symbol_id,
                "name": name,
                "qualname": qualname,
                "kind": kind,
                "module": self.module_name,
                "path": self.path,
                "lineno": line,
                "start_lineno": min(
                    [
                        line,
                        *(item.lineno for item in getattr(node, "decorator_list", [])),
                    ]
                ),
                "end_lineno": getattr(node, "end_lineno", line),
                "source": _source_for(node, self.source_lines),
            }
        )
        self.node_ids[id(node)] = symbol_id
        return symbol_id

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._add(node, node.name, "class")
        self.symbols[-1]["bases"] = [ast.unparse(base) for base in node.bases]
        self.scope.append(node.name)
        for child in node.body:
            self.visit(child)
        self.scope.pop()

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self._add(node, node.name, "function")
        self.scope.append(node.name)
        self.function_depth += 1
        for child in node.body:
            self.visit(child)
        self.function_depth -= 1
        self.scope.pop()

    def _visit_config_assignment(self, node: ast.Assign | ast.AnnAssign) -> None:
        if self.function_depth:
            return
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            if (
                isinstance(target, ast.Name)
                and target.id.isupper()
                and target.id != "__ALL__"
            ):
                self._add(node, target.id, "config")

    def visit_Assign(self, node: ast.Assign) -> None:
        self._visit_config_assignment(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self._visit_config_assignment(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)


class _ImportCollector(ast.NodeVisitor):
    def __init__(self, package_name: str) -> None:
        self.package_name = package_name
        self.scope: list[str] = []
        self.imports: list[dict[str, Any]] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.scope.append(node.name)
        for child in node.body:
            self.visit(child)
        self.scope.pop()

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.scope.append(node.name)
        for child in node.body:
            self.visit(child)
        self.scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def visit_Import(self, node: ast.Import) -> None:
        scope = ".".join(self.scope) or None
        for alias in node.names:
            self.imports.append(
                {
                    "module": alias.name,
                    "name": None,
                    "alias": alias.asname,
                    "line": node.lineno,
                    "scope": scope,
                    "statement": "import",
                }
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        scope = ".".join(self.scope) or None
        if node.level:
            package_parts = self.package_name.split(".") if self.package_name else []
            prefix = package_parts[: max(0, len(package_parts) - node.level + 1)]
            if node.module:
                prefix.extend(node.module.split("."))
            module_name = ".".join(prefix)
        else:
            module_name = node.module or ""

        for alias in node.names:
            self.imports.append(
                {
                    "module": module_name,
                    "name": alias.name,
                    "alias": alias.asname,
                    "line": node.lineno,
                    "scope": scope,
                    "statement": "from",
                    "level": node.level,
                }
            )


class _CallCollector(ast.NodeVisitor):
    def __init__(self, path: str, symbol_ids: dict[int, str]) -> None:
        self.path = path
        self.symbol_ids = symbol_ids
        self.scope: list[str] = []
        self.symbol_stack: list[str] = []
        self.call_target_depth = 0
        self.references: list[dict[str, Any]] = []

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        for decorator in node.decorator_list:
            self.visit(decorator)
        for default in [*node.args.defaults, *node.args.kw_defaults]:
            if default is not None:
                self.visit(default)
        self.scope.append(node.name)
        symbol_id = self.symbol_ids.get(id(node))
        if symbol_id:
            self.symbol_stack.append(symbol_id)
        for child in node.body:
            self.visit(child)
        if symbol_id:
            self.symbol_stack.pop()
        self.scope.pop()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        for decorator in node.decorator_list:
            self.visit(decorator)
        symbol_id = self.symbol_ids.get(id(node))
        if symbol_id:
            for base in node.bases:
                target = self._expression(base)
                if target:
                    self.references.append(
                        {
                            "from": symbol_id,
                            "to": None,
                            "target": target,
                            "kind": "inheritance",
                            "path": self.path,
                            "line": getattr(base, "lineno", node.lineno),
                            "resolved": False,
                            "confidence": "unresolved",
                        }
                    )
        self.scope.append(node.name)
        for child in node.body:
            self.visit(child)
        self.scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    @staticmethod
    def _expression(node: ast.AST) -> str | None:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Call) and isinstance(
                node.value.func, ast.Name
            ):
                return f"{node.value.func.id}.{node.attr}"
            base = _CallCollector._expression(node.value)
            return f"{base}.{node.attr}" if base else None
        return None

    def visit_Call(self, node: ast.Call) -> None:
        target = self._expression(node.func)
        if target:
            heuristic = isinstance(node.func, ast.Attribute) and isinstance(
                node.func.value, ast.Call
            )
            self.references.append(
                {
                    "from": self.symbol_stack[-1] if self.symbol_stack else None,
                    "to": None,
                    "target": target,
                    "kind": "call",
                    "path": self.path,
                    "line": node.lineno,
                    "resolved": False,
                    "confidence": "heuristic" if heuristic else "unresolved",
                }
            )
        self.call_target_depth += 1
        self.visit(node.func)
        self.call_target_depth -= 1
        for argument in node.args:
            self.visit(argument)
        for keyword in node.keywords:
            self.visit(keyword.value)

    def visit_Name(self, node: ast.Name) -> None:
        if self.call_target_depth or not isinstance(node.ctx, ast.Load):
            return
        self.references.append(
            {
                "from": self.symbol_stack[-1] if self.symbol_stack else None,
                "to": None,
                "target": node.id,
                "kind": "reference",
                "path": self.path,
                "line": node.lineno,
                "resolved": False,
                "confidence": "unresolved",
            }
        )


def parse_module(relative: Path, module_name: str, contents: bytes) -> dict[str, Any]:
    """Index one Python source file, including its declared source encoding."""
    path = relative.as_posix()
    record = {"id": module_name, "name": module_name, "path": path}
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(contents).readline)
        source = contents.decode(encoding)
        tree = ast.parse(source, filename=path)
    except (SyntaxError, UnicodeError) as error:
        message = (
            f"SyntaxError at line {error.lineno}: {error.msg}"
            if isinstance(error, SyntaxError)
            else str(error)
        )
        return {
            **record,
            "imports": [],
            "symbols": [],
            "references": [],
            "error": message,
        }

    lines = source.splitlines(keepends=True)
    symbol_collector = _SymbolCollector(module_name, path, lines)
    symbol_collector.visit(tree)
    package_name = (
        module_name
        if relative.name == "__init__.py"
        else module_name.rpartition(".")[0]
    )
    import_collector = _ImportCollector(package_name)
    import_collector.visit(tree)
    call_collector = _CallCollector(path, symbol_collector.node_ids)
    call_collector.visit(tree)
    for ref in call_collector.references:
        ref["source"] = lines[ref["line"] - 1].strip()

    statements = []
    exports = None
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        statements.append((node.lineno, node.end_lineno))
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(
                isinstance(target, ast.Name) and target.id == "__all__"
                for target in targets
            ):
                value = node.value
                if isinstance(value, (ast.List, ast.Tuple, ast.Set)) and all(
                    isinstance(item, ast.Constant) and isinstance(item.value, str)
                    for item in value.elts
                ):
                    exports = [item.value for item in value.elts]
    return {
        **record,
        "source": source,
        "exports": exports,
        "statements": statements,
        "imports": import_collector.imports,
        "symbols": symbol_collector.symbols,
        "references": call_collector.references,
    }


def _rust_crate_root(relative: Path, root_name: str) -> str:
    parts = list(relative.with_suffix("").parts)
    source_index = max(
        (index for index, part in enumerate(parts) if part == "src"), default=-1
    )
    if source_index >= 0:
        crate_parts = parts[:source_index]
        return ".".join(crate_parts) if crate_parts else root_name
    return root_name


def _rust_module_name(relative: Path, root_name: str) -> str:
    parts = list(relative.with_suffix("").parts)
    source_index = max(
        (index for index, part in enumerate(parts) if part == "src"), default=-1
    )
    if source_index >= 0:
        crate_parts = parts[:source_index]
        crate_root = ".".join(crate_parts) if crate_parts else root_name
        module_parts = parts[source_index + 1 :]
    else:
        crate_root = root_name
        module_parts = parts
    if module_parts and module_parts[-1] in {"lib", "main", "mod"}:
        module_parts.pop()
    return ".".join([crate_root, *module_parts])


def _rust_block_end(source: str, opening: int) -> int:
    depth = 0
    in_string = False
    escaped = False
    line_comment = False
    block_comment = 0
    index = opening
    while index < len(source):
        character = source[index]
        following = source[index + 1] if index + 1 < len(source) else ""
        if line_comment:
            if character == "\n":
                line_comment = False
        elif block_comment:
            if character == "/" and following == "*":
                block_comment += 1
                index += 1
            elif character == "*" and following == "/":
                block_comment -= 1
                index += 1
        elif in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
        elif character == "/" and following == "/":
            line_comment = True
            index += 1
        elif character == "/" and following == "*":
            block_comment = 1
            index += 1
        elif character == '"':
            in_string = True
        elif character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return opening + 1


def parse_rust_module(
    relative: Path, module_name: str, crate_root: str, contents: bytes
) -> dict[str, Any]:
    """Index common Rust declarations and statically named call/import edges."""
    path = relative.as_posix()
    try:
        source = contents.decode("utf-8")
    except UnicodeError as error:
        return {
            "id": module_name,
            "name": module_name,
            "path": path,
            "language": "rust",
            "crate_root": crate_root,
            "source": "",
            "imports": [],
            "symbols": [],
            "references": [],
            "error": str(error),
        }

    symbols: list[dict[str, Any]] = []
    ranges: list[tuple[int, int, str]] = []
    declaration_pattern = re.compile(
        r"(?m)^\s*(?:pub(?:\([^)]*\))?\s+)?"
        r"(?P<kind>struct|enum|union|trait|type|const|static)\s+"
        r"(?P<name>[A-Za-z_]\w*)\b"
    )
    for match in declaration_pattern.finditer(source):
        name = match.group("name")
        declaration_kind = match.group("kind")
        opening = source.find("{", match.end())
        semicolon = source.find(";", match.end())
        if opening >= 0 and (semicolon < 0 or opening < semicolon):
            end = _rust_block_end(source, opening)
        else:
            end = semicolon + 1 if semicolon >= 0 else match.end()
        line = source.count("\n", 0, match.start()) + 1
        end_line = source.count("\n", 0, max(match.start(), end - 1)) + 1
        symbol_id = f"{module_name}:{name}@{line}"
        symbol_kind = (
            "class"
            if declaration_kind in {"struct", "enum", "union", "trait"}
            else "type"
            if declaration_kind == "type"
            else "config"
        )
        symbols.append(
            {
                "id": symbol_id,
                "name": name,
                "qualname": name,
                "kind": symbol_kind,
                "module": module_name,
                "path": path,
                "lineno": line,
                "start_lineno": line,
                "end_lineno": end_line,
                "source": source[match.start() : end].rstrip(),
                "bases": [],
                "language": "rust",
            }
        )
        if symbol_kind == "class" and opening >= 0 and end > opening + 1:
            ranges.append((opening, end, name))

    impl_pattern = re.compile(
        r"\bimpl\b(?:\s*<[^>{}]*>)?\s+"
        r"(?:(?P<trait>[\w:]+(?:\s*<[^>{}]*>)?)\s+for\s+)?"
        r"(?P<type>[\w:]+)(?:\s*<[^>{}]*>)?\s*\{"
    )
    implementations: list[tuple[int, int, str, str | None, int]] = []
    for match in impl_pattern.finditer(source):
        opening = source.find("{", match.start(), match.end())
        end = _rust_block_end(source, opening)
        type_name = match.group("type").split("::")[-1]
        trait_name = match.group("trait")
        trait_name = trait_name.split("<", 1)[0].strip() if trait_name else None
        line = source.count("\n", 0, match.start()) + 1
        implementations.append((opening, end, type_name, trait_name, line))

    function_pattern = re.compile(
        r"(?m)^\s*(?:pub(?:\([^)]*\))?\s+)?"
        r"(?:(?:async|unsafe|const|extern\s+\"[^\"]+\")\s+)*"
        r"fn\s+([A-Za-z_]\w*)\b[^;{]*([;{])"
    )
    functions: list[tuple[dict[str, Any], int, int]] = []
    for match in function_pattern.finditer(source):
        name = match.group(1)
        terminator = match.group(2)
        opening = (
            source.find("{", match.start(), match.end()) if terminator == "{" else -1
        )
        owner_candidates = [
            (start, end, owner)
            for start, end, owner in ranges
            if start < match.start() < end
        ]
        owner_candidates.extend(
            (start, end, owner)
            for start, end, owner, _, _ in implementations
            if start < match.start() < end
        )
        owner = max(owner_candidates, default=(0, 0, ""), key=lambda item: item[0])[2]
        qualname = f"{owner}.{name}" if owner else name
        line = source.count("\n", 0, match.start()) + 1
        if opening >= 0:
            end = _rust_block_end(source, opening)
        else:
            end = match.end()
        end_line = source.count("\n", 0, max(match.start(), end - 1)) + 1
        symbol_id = f"{module_name}:{qualname}@{line}"
        record = {
            "id": symbol_id,
            "name": name,
            "qualname": qualname,
            "kind": "function",
            "module": module_name,
            "path": path,
            "lineno": line,
            "start_lineno": line,
            "end_lineno": end_line,
            "source": source[match.start() : end].rstrip(),
            "language": "rust",
        }
        symbols.append(record)
        if opening >= 0:
            functions.append((record, opening + 1, end - 1))

    symbols_by_name: dict[str, dict[str, Any]] = {
        item["name"]: item for item in symbols if item["kind"] == "class"
    }
    imports: list[dict[str, Any]] = []
    references: list[dict[str, Any]] = []

    def add_import(raw_path: str, line: int, alias: str | None = None) -> None:
        rust_path = raw_path.strip().removeprefix("::")
        crate_path = (
            rust_path.removeprefix("crate::")
            if rust_path.startswith("crate::")
            else None
        )
        if crate_path is not None and "::" not in crate_path:
            imports.append(
                {
                    "module": f"{crate_root}.{crate_path}",
                    "name": None,
                    "alias": alias or crate_path,
                    "line": line,
                    "scope": None,
                    "statement": "import",
                    "level": 0,
                    "language": "rust",
                }
            )
            return
        if rust_path.startswith("crate::"):
            rust_path = f"{crate_root}::{rust_path.removeprefix('crate::')}"
        elif rust_path.startswith("super::"):
            parent = module_name.rpartition(".")[0] or crate_root
            rust_path = f"{parent}::{rust_path.removeprefix('super::')}"
        parts = rust_path.split("::")
        if parts[-1] == "*":
            imported_module = ".".join(parts[:-1])
            imported_name = None
            local_name = alias or parts[-2]
        elif len(parts) == 1:
            imported_module = ".".join([crate_root, parts[0]])
            imported_name = None
            local_name = alias or parts[0]
        else:
            imported_module = ".".join(parts[:-1])
            imported_name = parts[-1]
            local_name = alias or imported_name
        imports.append(
            {
                "module": imported_module,
                "name": imported_name,
                "alias": local_name,
                "line": line,
                "scope": None,
                "statement": "from" if imported_name else "import",
                "level": 0,
                "language": "rust",
            }
        )

    use_pattern = re.compile(r"(?m)^\s*(?:pub(?:\([^)]*\))?\s+)?use\s+([^;]+);")
    for match in use_pattern.finditer(source):
        line = source.count("\n", 0, match.start()) + 1
        path_text = match.group(1).strip()
        group = re.match(r"(.+?)::\{([^{}]+)\}", path_text)
        if group:
            prefix = group.group(1)
            for name_text in group.group(2).split(","):
                if name_text.strip():
                    add_import(f"{prefix}::{name_text.strip()}", line)
            continue
        alias_match = re.match(r"(.+?)\s+as\s+([A-Za-z_]\w*)$", path_text)
        if alias_match:
            add_import(alias_match.group(1), line, alias_match.group(2))
        else:
            add_import(path_text, line)

    for record, body_start, body_end in functions:
        body = source[body_start:body_end]
        call_pattern = re.compile(r"(?<![\w])((?:[A-Za-z_]\w*(?:::|\.)?)+)\s*\(")
        for match in call_pattern.finditer(body):
            target = match.group(1).replace("::", ".")
            if target in {"if", "while", "for", "match", "loop", "return"}:
                continue
            offset = body_start + match.start()
            line = source.count("\n", 0, offset) + 1
            references.append(
                {
                    "from": record["id"],
                    "to": None,
                    "target": target,
                    "kind": "call",
                    "path": path,
                    "line": line,
                    "source": source.splitlines()[line - 1].strip(),
                    "resolved": False,
                    "confidence": "unresolved",
                }
            )

    for _, _, type_name, trait_name, line in implementations:
        if not trait_name:
            continue
        type_symbol = symbols_by_name.get(type_name)
        if type_symbol:
            references.append(
                {
                    "from": type_symbol["id"],
                    "to": None,
                    "target": trait_name.replace("::", "."),
                    "kind": "inheritance",
                    "path": path,
                    "line": line,
                    "source": source.splitlines()[line - 1].strip(),
                    "resolved": False,
                    "confidence": "unresolved",
                }
            )

    return {
        "id": module_name,
        "name": module_name,
        "path": path,
        "language": "rust",
        "crate_root": crate_root,
        "source": source if not symbols else "",
        "exports": None,
        "statements": [],
        "imports": imports,
        "symbols": symbols,
        "references": references,
    }


def _symbol_indexes(
    modules: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    by_id: dict[str, dict[str, Any]] = {}
    by_qualname: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for module in modules:
        for symbol in module["symbols"]:
            by_id[symbol["id"]] = symbol
            by_qualname[f"{module['id']}:{symbol['qualname']}"].append(symbol)
    return by_id, by_qualname


def _resolve_index(modules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    module_by_name = {module["name"]: module for module in modules}
    symbols_by_id, symbols_by_qualname = _symbol_indexes(modules)
    reexports: dict[tuple[str, str], tuple[str, str]] = {}
    for module in modules:
        for item in module["imports"]:
            base_module = item["module"]
            imported_name = item["name"]
            candidate = (
                f"{base_module}.{imported_name}"
                if imported_name and base_module
                else (imported_name or base_module)
            )
            destination = candidate if candidate in module_by_name else base_module
            resolved_module = module_by_name.get(destination)
            item["target"] = resolved_module["id"] if resolved_module else None
            item["resolved"] = resolved_module is not None
            item["confidence"] = "static" if resolved_module else "unresolved"
            if item["scope"] is None and imported_name and destination == base_module:
                reexports[module["name"], item["alias"] or imported_name] = (
                    base_module,
                    imported_name,
                )

    def resolve_import(
        module: dict[str, Any], scope: str | None, name: str
    ) -> str | None:
        scope_name = scope
        while True:
            for item in module["imports"]:
                imported_as = (
                    item["alias"] or item["name"] or item["module"].split(".")[0]
                )
                if item["scope"] == scope_name and imported_as == name:
                    if item["statement"] == "import":
                        return f"module:{item['module']}:{'alias' if item['alias'] else 'root'}"
                    if item["module"] and item["name"]:
                        imported_module = f"{item['module']}.{item['name']}"
                        if imported_module in module_by_name:
                            return f"module:{imported_module}:alias"
                        return f"symbol:{item['module']}:{item['name']}"
                    return f"module:{item['module']}:alias"
            if scope_name is None:
                break
            scope_name = _parent_scope(scope_name)
        return None

    def resolve_symbol(module_name: str, qualname: str) -> list[dict[str, Any]]:
        # Follow explicit top-level re-exports, including aliases and class members.
        seen = set()
        while (module_name, qualname) not in seen:
            seen.add((module_name, qualname))
            candidates = symbols_by_qualname.get(f"{module_name}:{qualname}", [])
            if candidates:
                return candidates
            source_layout = f"src.{module_name}"
            if source_layout in module_by_name:
                module_name = source_layout
                continue
            name, dot, suffix = qualname.partition(".")
            original = reexports.get((module_name, name))
            if not original:
                break
            module_name, name = original
            qualname = name + dot + suffix
        return []

    for module in modules:
        for item in module["imports"]:
            target = item["name"]
            if target and item["target"] == item["module"]:
                candidates = resolve_symbol(item["module"], target)
                if len(candidates) == 1:
                    item["symbol"] = candidates[0]["id"]
        resolved_references = []
        for reference in module["references"]:
            target_name = reference["target"]
            from_symbol = symbols_by_id.get(reference["from"])
            scope = from_symbol["qualname"] if from_symbol else None
            target_id: str | None = None
            confidence = (
                reference["confidence"]
                if reference["confidence"] == "heuristic"
                else "static"
            )

            parts = target_name.split(".")
            imported = resolve_import(module, scope, parts[0])
            if imported and imported.startswith("module:") and len(parts) > 1:
                _, candidate_module, import_style = imported.split(":", 2)
                remainder = parts[1:]
                if import_style == "root":
                    imported_tail = candidate_module.split(".")[1:]
                    if remainder[: len(imported_tail)] == imported_tail:
                        remainder = remainder[len(imported_tail) :]
                candidates = (
                    resolve_symbol(candidate_module, ".".join(remainder))
                    if remainder
                    else []
                )
                if len(candidates) == 1:
                    target_id = candidates[0]["id"]
            elif imported and imported.startswith("symbol:"):
                _, import_module, import_name = imported.split(":", 2)
                tail = ".".join(parts[1:])
                qualname = f"{import_name}.{tail}" if tail else import_name
                candidates = resolve_symbol(import_module, qualname)
                if len(candidates) == 1:
                    target_id = candidates[0]["id"]

            if target_id is None and len(parts) == 1:
                current_scope = scope
                while current_scope:
                    candidates = resolve_symbol(
                        module["name"], f"{current_scope}.{target_name}"
                    )
                    if len(candidates) == 1:
                        target_id = candidates[0]["id"]
                        break
                    current_scope = _parent_scope(current_scope)
                if target_id is None:
                    candidates = resolve_symbol(module["name"], target_name)
                    if len(candidates) == 1:
                        target_id = candidates[0]["id"]

            if target_id is None and len(parts) > 1 and not imported:
                candidates = resolve_symbol(module["name"], target_name)
                if len(candidates) == 1:
                    target_id = candidates[0]["id"]

            if target_id is not None:
                target_symbol = symbols_by_id[target_id]
                if (
                    reference["kind"] == "reference"
                    and target_symbol["kind"] != "config"
                ):
                    continue
                reference["to"] = target_id
                reference["resolved"] = True
                reference["confidence"] = confidence
                resolved_references.append(reference)
            else:
                reference["confidence"] = "unresolved"
                if reference["kind"] != "reference":
                    resolved_references.append(reference)
        module["references"] = resolved_references

    symbols = list(symbols_by_id.values())

    # Resolve `self.method()` and simple local instances as explicit, labeled heuristics.
    for module in modules:
        references = [ref for ref in module["references"] if not ref["resolved"]]
        if not references:
            continue
        classes: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for symbol in module["symbols"]:
            if symbol["kind"] == "function" and "." in symbol["qualname"]:
                classes[symbol["qualname"].rsplit(".", 1)[0]].append(symbol)
        for reference in references:
            caller = symbols_by_id.get(reference["from"])
            if not caller:
                continue
            target_parts = reference["target"].split(".")
            if len(target_parts) != 2 or target_parts[0] not in {"self", "cls"}:
                continue
            class_name = (
                caller["qualname"].rsplit(".", 1)[0]
                if "." in caller["qualname"]
                else ""
            )
            candidates = [
                symbol
                for symbol in classes.get(class_name, [])
                if symbol["name"] == target_parts[1]
            ]
            if len(candidates) == 1:
                reference["to"] = candidates[0]["id"]
                reference["resolved"] = True
                reference["confidence"] = "heuristic"

    return symbols


def _git_context(project: Path) -> tuple[str | None, list[dict[str, str]]]:
    """Return the indexed Git revision and tracked/untracked workspace changes."""
    try:
        top_result = subprocess.run(
            ["git", "-C", str(project), "rev-parse", "--show-toplevel"],
            capture_output=True,
            check=True,
            text=True,
        )
        repository = Path(top_result.stdout.strip()).resolve()
        project_prefix = project.resolve().relative_to(repository).as_posix()
        if project_prefix == ".":
            project_prefix = ""
        revision_result = subprocess.run(
            ["git", "-C", str(repository), "rev-parse", "HEAD"],
            capture_output=True,
            check=True,
            text=True,
        )
        status_result = subprocess.run(
            [
                "git",
                "-C",
                str(repository),
                "status",
                "--porcelain=v1",
                "-z",
                "--untracked-files=all",
                "--no-renames",
                "--",
                project_prefix or ".",
            ],
            capture_output=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError, ValueError):
        return None, []

    changed: list[dict[str, str]] = []
    for entry in status_result.stdout.split(b"\0"):
        if len(entry) < 4:
            continue
        raw_status = entry[:2].decode("ascii", errors="replace").strip()
        raw_path = entry[3:].decode("utf-8", errors="surrogateescape")
        if project_prefix and raw_path.startswith(project_prefix + "/"):
            raw_path = raw_path[len(project_prefix) + 1 :]
        elif project_prefix and raw_path != project_prefix:
            continue
        status = raw_status or "?"
        changed.append({"path": raw_path, "status": status})
    return revision_result.stdout.strip() or None, changed


def index_project(root: str | Path) -> dict[str, Any]:
    """Build an in-memory Atlas index for CLI views that do not need to write files."""
    from .database_map import extract_database_map

    project = Path(root).expanduser().resolve()
    if not project.is_dir():
        raise ValueError(f"project directory does not exist: {project}")

    source_files = sorted(
        path
        for path in project.rglob("*")
        if path.is_file()
        and path.suffix in {".py", ".rs"}
        and not any(
            part in SKIP_DIRECTORIES for part in path.relative_to(project).parts
        )
    )
    modules = []
    for path in source_files:
        relative = path.relative_to(project)
        contents = path.read_bytes()
        if path.suffix == ".py":
            modules.append(
                parse_module(relative, _module_name(relative, project.name), contents)
            )
        else:
            modules.append(
                parse_rust_module(
                    relative,
                    _rust_module_name(relative, project.name),
                    _rust_crate_root(relative, project.name),
                    contents,
                )
            )
    symbols = _resolve_index(modules)
    references = [reference for module in modules for reference in module["references"]]
    revision, changed_files = _git_context(project)
    changed_by_path = {item["path"]: item["status"] for item in changed_files}
    for module in modules:
        module["package"] = module["name"].split(".", 1)[0]
        module["change_status"] = changed_by_path.get(module["path"])
        module["changed"] = module["change_status"] is not None
    return {
        "version": 1,
        "root": project.name,
        "git_revision": revision,
        "changed_files": changed_files,
        "modules": modules,
        "symbols": symbols,
        "references": references,
        "routes": extract_routes(project, modules),
        "database_map": {
            **extract_database_map(project),
            "project": project.name,
        },
    }


def scan(root: str | Path, out: str | Path) -> dict[str, Any]:
    from .architecture import build_graph
    from .architecture.render import render_html, render_mermaid, render_svg
    from .database_map_render import render_html as render_database_map_html
    from .database_map_render import render_mermaid as render_database_map_mermaid

    project = Path(root).expanduser().resolve()
    output = Path(out).expanduser().resolve()
    data = index_project(project)
    data["architecture"] = build_graph(data)
    data["source_root"] = Path(os.path.relpath(project, output)).as_posix()
    output.mkdir(parents=True, exist_ok=True)
    (output / "index.json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf-8"
    )
    (output / "database_map.json").write_text(
        json.dumps(data["database_map"], indent=2) + "\n", encoding="utf-8"
    )

    web_dir = Path(__file__).with_name("web")
    if web_dir.is_dir():
        shutil.copytree(web_dir, output, dirs_exist_ok=True)
    for extension, render in (
        ("html", render_html),
        ("svg", render_svg),
        ("mmd", render_mermaid),
    ):
        (output / f"architecture.{extension}").write_text(
            render(data["architecture"]), encoding="utf-8"
        )
    for extension, contents in (
        ("html", render_database_map_html(data["database_map"], data["source_root"])),
        ("mmd", render_database_map_mermaid(data["database_map"])),
    ):
        (output / f"database_map.{extension}").write_text(contents, encoding="utf-8")
    return data
