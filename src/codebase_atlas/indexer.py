from __future__ import annotations

import ast
import json
import shutil
import tokenize
from collections import defaultdict
from pathlib import Path
from typing import Any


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
    if parts[-1] == "__init__":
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
                "end_lineno": getattr(node, "end_lineno", line),
                "source": _source_for(node, self.source_lines),
            }
        )
        self.node_ids[id(node)] = symbol_id
        return symbol_id

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._add(node, node.name, "class")
        self.scope.append(node.name)
        for child in node.body:
            self.visit(child)
        self.scope.pop()

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self._add(node, node.name, "function")
        self.scope.append(node.name)
        for child in node.body:
            self.visit(child)
        self.scope.pop()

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
            if isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name):
                return f"{node.value.func.id}.{node.attr}"
            base = _CallCollector._expression(node.value)
            return f"{base}.{node.attr}" if base else None
        return None

    def visit_Call(self, node: ast.Call) -> None:
        target = self._expression(node.func)
        if target:
            heuristic = isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Call)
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
        self.generic_visit(node)


def _module_record(path: Path, root: Path) -> dict[str, Any]:
    relative = path.relative_to(root)
    module_name = _module_name(relative, root.name)
    package_name = module_name if path.name == "__init__.py" else module_name.rpartition(".")[0]
    with tokenize.open(path) as source_file:
        source = source_file.read()
    lines = source.splitlines(keepends=True)
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError as error:
        return {
            "id": module_name,
            "name": module_name,
            "path": relative.as_posix(),
            "imports": [],
            "symbols": [],
            "references": [],
            "error": f"SyntaxError at line {error.lineno}: {error.msg}",
        }

    symbol_collector = _SymbolCollector(module_name, relative.as_posix(), lines)
    symbol_collector.visit(tree)
    import_collector = _ImportCollector(package_name)
    import_collector.visit(tree)
    call_collector = _CallCollector(relative.as_posix(), symbol_collector.node_ids)
    call_collector.visit(tree)
    return {
        "id": module_name,
        "name": module_name,
        "path": relative.as_posix(),
        "imports": import_collector.imports,
        "symbols": symbol_collector.symbols,
        "references": call_collector.references,
    }


def _python_files(root: Path) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*.py")
        if not any(part in SKIP_DIRECTORIES for part in path.relative_to(root).parts)
    )


def _symbol_indexes(modules: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]]]:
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
    for module in modules:
        for item in module["imports"]:
            base_module = item["module"]
            imported_name = item["name"]
            candidate = f"{base_module}.{imported_name}" if imported_name and base_module else (imported_name or base_module)
            destination = candidate if candidate in module_by_name else base_module
            resolved_module = module_by_name.get(destination)
            item["target"] = resolved_module["id"] if resolved_module else None
            item["resolved"] = resolved_module is not None
            item["confidence"] = "static" if resolved_module else "unresolved"

    def resolve_import(module: dict[str, Any], scope: str | None, name: str) -> str | None:
        scope_name = scope
        while True:
            for item in module["imports"]:
                imported_as = item["alias"] or item["name"] or item["module"].split(".")[0]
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
        return symbols_by_qualname.get(f"{module_name}:{qualname}", [])

    for module in modules:
        for reference in module["references"]:
            target_name = reference["target"]
            from_symbol = symbols_by_id.get(reference["from"])
            scope = from_symbol["qualname"] if from_symbol else None
            target_id: str | None = None
            confidence = reference["confidence"] if reference["confidence"] == "heuristic" else "static"

            parts = target_name.split(".")
            imported = resolve_import(module, scope, parts[0])
            if imported and imported.startswith("module:") and len(parts) > 1:
                _, candidate_module, import_style = imported.split(":", 2)
                remainder = parts[1:]
                if import_style == "root":
                    imported_tail = candidate_module.split(".")[1:]
                    if remainder[: len(imported_tail)] == imported_tail:
                        remainder = remainder[len(imported_tail) :]
                candidates = resolve_symbol(candidate_module, ".".join(remainder)) if remainder else []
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
                    candidates = resolve_symbol(module["name"], f"{current_scope}.{target_name}")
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
                reference["to"] = target_id
                reference["resolved"] = True
                reference["confidence"] = confidence
            else:
                reference["confidence"] = "unresolved"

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
            class_name = caller["qualname"].rsplit(".", 1)[0] if "." in caller["qualname"] else ""
            candidates = [symbol for symbol in classes.get(class_name, []) if symbol["name"] == target_parts[1]]
            if len(candidates) == 1:
                reference["to"] = candidates[0]["id"]
                reference["resolved"] = True
                reference["confidence"] = "heuristic"

    return symbols


def scan(root: str | Path, out: str | Path) -> dict[str, Any]:
    project = Path(root).expanduser().resolve()
    output = Path(out).expanduser().resolve()
    if not project.is_dir():
        raise ValueError(f"project directory does not exist: {project}")

    modules = [_module_record(path, project) for path in _python_files(project)]
    symbols = _resolve_index(modules)
    references = [reference for module in modules for reference in module["references"]]
    data = {
        "version": 1,
        "root": project.name,
        "modules": modules,
        "symbols": symbols,
        "references": references,
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "index.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    web_dir = Path(__file__).with_name("web")
    if web_dir.is_dir():
        shutil.copytree(web_dir, output, dirs_exist_ok=True)
    return data
