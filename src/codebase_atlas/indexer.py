from __future__ import annotations

import ast
import io
import json
import os
import shutil
import subprocess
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


def _python_files(root: Path) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*.py")
        if not any(part in SKIP_DIRECTORIES for part in path.relative_to(root).parts)
    )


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


def _dotted_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted_name(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


def _string_value(node: ast.AST | None) -> str | None:
    return (
        node.value
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        else None
    )


def _keyword(call: ast.Call, name: str) -> ast.AST | None:
    return next((item.value for item in call.keywords if item.arg == name), None)


def _route_index(project: Path, modules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collect framework route declarations and the literal prefixes that mount them."""
    module_by_name = {module["id"]: module for module in modules}
    states: dict[str, dict[str, Any]] = {}
    route_objects: dict[str, dict[str, Any]] = {}
    mounts: list[dict[str, Any]] = []
    declarations: list[dict[str, Any]] = []

    for module in modules:
        source_path = project / module["path"]
        try:
            with tokenize.open(source_path) as source_file:
                tree = ast.parse(source_file.read(), filename=str(source_path))
        except (OSError, SyntaxError, UnicodeError):
            continue

        state: dict[str, Any] = {
            "tree": tree,
            "framework_imports": {},
            "module_aliases": {},
            "object_aliases": {},
            "module": module,
        }
        states[module["id"]] = state

        for imported in module["imports"]:
            local_name = (
                imported["alias"]
                or imported["name"]
                or imported["module"].split(".")[0]
            )
            imported_module = imported["module"]
            imported_name = imported["name"]
            framework = None
            if imported_module == "fastapi" and imported_name in {
                "FastAPI",
                "APIRouter",
            }:
                framework = (
                    "fastapi",
                    "app" if imported_name == "FastAPI" else "router",
                )
            elif (
                imported_module in {"fastapi.routing"} and imported_name == "APIRouter"
            ):
                framework = ("fastapi", "router")
            elif imported_module == "flask" and imported_name in {"Flask", "Blueprint"}:
                framework = (
                    "flask",
                    "app" if imported_name == "Flask" else "blueprint",
                )
            if framework:
                state["framework_imports"][local_name] = framework

            if imported["statement"] == "from" and imported["name"]:
                target_module = imported.get("target") or imported_module
                if target_module in module_by_name:
                    state["object_aliases"][local_name] = (
                        f"{target_module}:{imported_name}"
                    )
            elif imported["statement"] == "import":
                target_module = imported.get("target") or imported_module
                if target_module in module_by_name:
                    state["module_aliases"][local_name] = target_module

        for imported in module["imports"]:
            imported_module = imported["module"]
            if imported["statement"] == "import":
                imported_root = imported_module.split(".")[0]
                if imported_root in {"fastapi", "flask"}:
                    local_name = imported["alias"] or imported_root
                    state["framework_imports"][local_name] = (imported_root, "module")

    def constructor_kind(
        module_id: str, function_name: str | None
    ) -> tuple[str, str] | None:
        if not function_name:
            return None
        state = states[module_id]
        if function_name in state["framework_imports"]:
            return state["framework_imports"][function_name]
        parts = function_name.split(".")
        if len(parts) == 2 and parts[0] in state["framework_imports"]:
            framework, _ = state["framework_imports"][parts[0]]
            class_name = parts[1]
            if framework == "fastapi" and class_name == "FastAPI":
                return (framework, "app")
            if framework == "fastapi" and class_name == "APIRouter":
                return (framework, "router")
            if framework == "flask" and class_name == "Flask":
                return (framework, "app")
            if framework == "flask" and class_name == "Blueprint":
                return (framework, "blueprint")
        return None

    def assignment_target(node: ast.AST) -> str | None:
        return node.id if isinstance(node, ast.Name) else None

    for module_id, state in states.items():
        module = state["module"]
        tree = state["tree"]
        # App, router, and blueprint instances are module-level objects in ordinary
        # FastAPI and Flask applications. Record their literal prefixes directly.
        for statement in tree.body:
            if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
                continue
            value = statement.value
            if value is None or not isinstance(value, ast.Call):
                continue
            kind = constructor_kind(module_id, _dotted_name(value.func))
            if not kind:
                continue
            targets = (
                statement.targets
                if isinstance(statement, ast.Assign)
                else [statement.target]
            )
            for target in targets:
                name = assignment_target(target)
                if not name:
                    continue
                framework, object_kind = kind
                prefix_node = (
                    _keyword(value, "prefix")
                    if object_kind == "router"
                    else _keyword(value, "url_prefix")
                    if object_kind == "blueprint"
                    else None
                )
                prefix = _string_value(prefix_node)
                prefix_expression = (
                    ast.unparse(prefix_node)
                    if prefix_node is not None and prefix is None
                    else None
                )
                object_id = f"{module_id}:{name}"
                route_objects[object_id] = {
                    "framework": framework,
                    "kind": object_kind,
                    "prefix": prefix,
                    "prefix_expression": prefix_expression,
                }
                state["object_aliases"][name] = object_id

        # Simple module-level aliases such as `api = router` preserve route ownership.
        for statement in tree.body:
            if (
                not isinstance(statement, (ast.Assign, ast.AnnAssign))
                or statement.value is None
            ):
                continue
            target_nodes = (
                statement.targets
                if isinstance(statement, ast.Assign)
                else [statement.target]
            )
            source_name = _dotted_name(statement.value)
            if not source_name or "." in source_name:
                continue
            source_object = state["object_aliases"].get(source_name)
            if source_object:
                for target in target_nodes:
                    name = assignment_target(target)
                    if name:
                        state["object_aliases"][name] = source_object

    def resolve_object(module_id: str, expression: ast.AST | str | None) -> str | None:
        state = states.get(module_id)
        if not state or expression is None:
            return None
        dotted = expression if isinstance(expression, str) else _dotted_name(expression)
        if not dotted:
            return None
        if dotted in state["object_aliases"]:
            candidate = state["object_aliases"][dotted]
            return candidate if candidate in route_objects else None
        parts = dotted.split(".")
        if parts[0] in state["module_aliases"] and len(parts) > 1:
            candidate = f"{state['module_aliases'][parts[0]]}:{'.'.join(parts[1:])}"
            return candidate if candidate in route_objects else None
        if parts[0] in state["object_aliases"]:
            candidate = state["object_aliases"][parts[0]]
            return candidate if len(parts) == 1 and candidate in route_objects else None
        # Handle `import package.routes` followed by `package.routes.router`.
        for alias in state["module_aliases"]:
            if dotted.startswith(f"{alias}."):
                remainder = dotted[len(alias) + 1 :]
                candidates = [
                    name
                    for name in module_by_name
                    if name.endswith("." + remainder.rsplit(".", 1)[0])
                    or name == remainder.rsplit(".", 1)[0]
                ]
                for imported_module in candidates:
                    candidate = f"{imported_module}:{remainder.rsplit('.', 1)[-1]}"
                    if candidate in route_objects:
                        return candidate
        return None

    for module_id, state in states.items():
        tree = state["tree"]
        module = state["module"]
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(
                node.func, ast.Attribute
            ):
                continue
            method = node.func.attr
            parent_object = resolve_object(module_id, node.func.value)
            if not parent_object:
                continue
            framework = route_objects[parent_object]["framework"]
            if framework == "fastapi" and method == "include_router":
                child_expression = (
                    node.args[0] if node.args else _keyword(node, "router")
                )
                child_object = resolve_object(module_id, child_expression)
                if child_object:
                    prefix_node = _keyword(node, "prefix")
                    mounts.append(
                        {
                            "parent": parent_object,
                            "child": child_object,
                            "prefix": _string_value(prefix_node),
                            "prefix_expression": ast.unparse(prefix_node)
                            if prefix_node is not None
                            and _string_value(prefix_node) is None
                            else None,
                        }
                    )
            elif framework == "flask" and method == "register_blueprint":
                child_expression = (
                    node.args[0] if node.args else _keyword(node, "blueprint")
                )
                child_object = resolve_object(module_id, child_expression)
                if child_object:
                    prefix_node = _keyword(node, "url_prefix")
                    mounts.append(
                        {
                            "parent": parent_object,
                            "child": child_object,
                            "prefix": _string_value(prefix_node),
                            "prefix_expression": ast.unparse(prefix_node)
                            if prefix_node is not None
                            and _string_value(prefix_node) is None
                            else None,
                        }
                    )

    def route_prefix_chains(
        object_id: str, parents: tuple[str, ...] = ()
    ) -> list[list[dict[str, str | None]]]:
        if object_id in parents:
            return []
        item = route_objects[object_id]
        own = {"literal": item["prefix"], "expression": item["prefix_expression"]}
        incoming = [mount for mount in mounts if mount["child"] == object_id]
        if not incoming:
            return [[own]] if item["kind"] in {"router", "blueprint"} else [[]]
        chains: list[list[dict[str, str | None]]] = []
        for mount in incoming:
            for parent_chain in route_prefix_chains(
                mount["parent"], (*parents, object_id)
            ):
                mount_prefix = {
                    "literal": mount["prefix"],
                    "expression": mount["prefix_expression"],
                }
                if item["framework"] == "flask" and item["kind"] == "blueprint":
                    # Flask's register_blueprint(url_prefix=...) replaces the
                    # blueprint's declared url_prefix when one is supplied.
                    effective_prefix = (
                        mount_prefix
                        if mount_prefix["literal"] is not None
                        or mount_prefix["expression"]
                        else own
                    )
                    chains.append([*parent_chain, effective_prefix])
                else:
                    chains.append([*parent_chain, mount_prefix, own])
        return chains

    http_methods = {"get", "post", "put", "delete", "options", "head", "patch", "trace"}

    def method_values(
        call: ast.Call, decorator_method: str, framework: str
    ) -> list[str]:
        if decorator_method in http_methods:
            return [decorator_method.upper()]
        methods_node = _keyword(call, "methods")
        if isinstance(methods_node, (ast.List, ast.Tuple, ast.Set)):
            values = [_string_value(value) for value in methods_node.elts]
            result = sorted({value.upper() for value in values if value})
            if result:
                return result
        return ["GET"]

    for module_id, state in states.items():
        module = state["module"]
        tree = state["tree"]

        def visit_scope(
            body: list[ast.stmt],
            scope: list[str],
            module_id: str = module_id,
            module: dict[str, Any] = module,
        ) -> None:
            for node in body:
                if isinstance(node, ast.ClassDef):
                    visit_scope(node.body, [*scope, node.name])
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    qualname = ".".join([*scope, node.name])
                    handler_id = f"{module_id}:{qualname}@{node.lineno}"
                    for decorator in node.decorator_list:
                        call = decorator if isinstance(decorator, ast.Call) else None
                        function = call.func if call else decorator
                        if not isinstance(function, ast.Attribute):
                            continue
                        container_id = resolve_object(module_id, function.value)
                        if not container_id:
                            continue
                        container = route_objects[container_id]
                        decorator_method = function.attr
                        if decorator_method not in http_methods | {
                            "route",
                            "api_route",
                        }:
                            continue
                        if (
                            decorator_method == "api_route"
                            and container["framework"] != "fastapi"
                        ):
                            continue
                        path_node = (
                            call.args[0]
                            if call and call.args
                            else (
                                _keyword(call, "path") or _keyword(call, "rule")
                                if call
                                else None
                            )
                        )
                        literal_path = _string_value(path_node)
                        path_expression = (
                            ast.unparse(path_node)
                            if path_node is not None and literal_path is None
                            else None
                        )
                        methods = (
                            method_values(
                                call, decorator_method, container["framework"]
                            )
                            if call
                            else [decorator_method.upper()]
                        )
                        for chain_number, chain in enumerate(
                            route_prefix_chains(container_id)
                        ):
                            literal_prefixes = [
                                part["literal"] for part in chain if part["literal"]
                            ]
                            dynamic_prefixes = [
                                part["expression"]
                                for part in chain
                                if part["expression"]
                            ]
                            pieces = [
                                f"{part['literal']!r}"
                                if part["literal"] is not None
                                else part["expression"]
                                for part in chain
                                if part["literal"] is not None or part["expression"]
                            ]
                            if literal_path is not None:
                                pieces.append(repr(literal_path))
                            elif path_expression:
                                pieces.append(path_expression)
                            route_resolved = (
                                literal_path is not None and not dynamic_prefixes
                            )
                            resolved_path = literal_path
                            if route_resolved and literal_prefixes:
                                combined_prefix = "".join(
                                    prefix.rstrip("/") for prefix in literal_prefixes
                                )
                                resolved_path = (
                                    combined_prefix.rstrip("/")
                                    + "/"
                                    + literal_path.lstrip("/")
                                )
                            declarations.append(
                                {
                                    "id": f"{handler_id}:{decorator_method}:{getattr(decorator, 'lineno', node.lineno)}:{chain_number}",
                                    "framework": container["framework"],
                                    "methods": methods,
                                    "path": resolved_path if route_resolved else None,
                                    "path_expression": " + ".join(pieces)
                                    if not route_resolved and pieces
                                    else path_expression,
                                    "resolved": route_resolved,
                                    "prefixes": literal_prefixes,
                                    "handler": handler_id,
                                    "handler_name": node.name,
                                    "module": module_id,
                                    "source_path": module["path"],
                                    "lineno": node.lineno,
                                }
                            )
                    visit_scope(node.body, [*scope, node.name])

        visit_scope(tree.body, [])

    declarations.sort(
        key=lambda item: (
            item["source_path"],
            item["lineno"],
            item["path"] or item["path_expression"] or "",
        )
    )
    return declarations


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

    modules = [
        parse_module(
            path.relative_to(project),
            _module_name(path.relative_to(project), project.name),
            path.read_bytes(),
        )
        for path in _python_files(project)
    ]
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
        "routes": _route_index(project, modules),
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
