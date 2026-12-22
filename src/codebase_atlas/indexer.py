from __future__ import annotations

import ast
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tokenize
from collections import defaultdict
from datetime import datetime, timezone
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
    ".tmp",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "venv",
}


def _content_hash(contents: bytes) -> str:
    """Return the stable fingerprint used to decide whether a file changed."""
    return hashlib.sha256(contents).hexdigest()


def _source_files(project: Path) -> list[Path]:
    """Enumerate indexable source files with the same rules as ``index_project``."""
    source_files: list[Path] = []
    for directory, child_directories, filenames in os.walk(project):
        child_directories[:] = sorted(
            name for name in child_directories if name not in SKIP_DIRECTORIES
        )
        source_files.extend(
            path
            for filename in filenames
            if (path := Path(directory) / filename).is_file()
            and path.suffix in {".py", ".rs"}
        )
    source_files.sort()
    return source_files


def _normalise_incremental_paths(
    project: Path, paths: list[str | Path] | None
) -> list[str] | None:
    """Resolve optional project-relative file or directory refresh scopes."""
    if paths is None:
        return None
    if not paths:
        raise ValueError("at least one incremental path is required")

    scopes: set[str] = set()
    for raw_path in paths:
        requested = Path(raw_path).expanduser()
        candidate = requested if requested.is_absolute() else project / requested
        resolved_candidate = candidate.resolve()
        try:
            relative = resolved_candidate.relative_to(project).as_posix()
        except ValueError as error:
            raise ValueError(
                f"incremental path must be inside project directory: {raw_path}"
            ) from error

        if resolved_candidate.is_file() and resolved_candidate.suffix not in {
            ".py",
            ".rs",
        }:
            raise ValueError(
                f"incremental path must be a Python or Rust source file or directory: {raw_path}"
            )

        if candidate.is_symlink() and candidate.suffix in {".py", ".rs"}:
            resolved_parent = candidate.parent.resolve()
            try:
                relative = (
                    (resolved_parent / candidate.name).relative_to(project).as_posix()
                )
            except ValueError:
                pass
        scopes.add(relative)

    ordered_scopes = sorted(scopes)
    return [
        scope
        for scope in ordered_scopes
        if not any(
            parent == "." or scope.startswith(parent + "/")
            for parent in ordered_scopes
            if parent != scope
        )
    ]


def _source_files_in_scopes(project: Path, scopes: list[str] | None) -> list[Path]:
    """Enumerate sources only within selected scopes, or the full project."""
    if scopes is None:
        return _source_files(project)

    source_files: set[Path] = set()
    for scope in scopes:
        target = project / scope
        relative_parts = Path(scope).parts if scope != "." else ()
        if any(part in SKIP_DIRECTORIES for part in relative_parts):
            continue
        if target.is_file():
            if target.suffix in {".py", ".rs"}:
                source_files.add(target)
            continue
        if not target.is_dir():
            continue
        for directory, child_directories, filenames in os.walk(target):
            child_directories[:] = sorted(
                name for name in child_directories if name not in SKIP_DIRECTORIES
            )
            source_files.update(
                path
                for filename in filenames
                if (path := Path(directory) / filename).is_file()
                and path.suffix in {".py", ".rs"}
            )
    return sorted(source_files)


def _is_in_incremental_scope(path: str, scopes: list[str] | None) -> bool:
    return scopes is None or any(
        scope == "." or path == scope or path.startswith(scope + "/")
        for scope in scopes
    )


def _rust_library_roots(
    project: Path, source_files: list[Path], root_name: str
) -> set[str]:
    library_roots: set[str] = set()
    for path in source_files:
        if path.suffix != ".rs":
            continue
        relative = path.relative_to(project)
        parts = relative.with_suffix("").parts
        source_index = max(
            (index for index, part in enumerate(parts) if part == "src"), default=-1
        )
        if source_index < 0:
            continue
        crate_root = _rust_crate_root(relative, root_name)
        crate_path = Path(*parts[:source_index])
        if (project / crate_path / "src" / "lib.rs").is_file():
            library_roots.add(crate_root)
    return library_roots


def _module_for_source(
    path: Path,
    project: Path,
    contents: bytes,
    library_roots: set[str],
) -> dict[str, Any]:
    """Parse one source path using the same module naming rules as a full scan."""
    relative = path.relative_to(project)
    if path.suffix == ".py":
        module = parse_module(relative, _module_name(relative, project.name), contents)
    else:
        crate_root = _rust_crate_root(relative, project.name)
        module = parse_rust_module(
            relative,
            _rust_module_name(
                relative,
                project.name,
                has_library_root=crate_root in library_roots,
            ),
            crate_root,
            contents,
        )
    module["content_hash"] = _content_hash(contents)
    return module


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


class _FunctionBindings(ast.NodeVisitor):
    """Collect names that prevent a call from resolving as a module symbol."""

    def __init__(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.names: set[str] = set()
        self.imports: set[str] = set()
        self.stores: set[str] = set()
        self.globals: set[str] = set()
        self.nonlocals: set[str] = set()
        args = node.args
        self.names.update(
            arg.arg
            for arg in [
                *args.posonlyargs,
                *args.args,
                *args.kwonlyargs,
                *([args.vararg] if args.vararg else []),
                *([args.kwarg] if args.kwarg else []),
            ]
        )
        for child in node.body:
            self.visit(child)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.stores.add(node.id)

    def visit_Import(self, node: ast.Import) -> None:
        self.imports.update(
            alias.asname or alias.name.split(".")[0] for alias in node.names
        )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self.imports.update(
            alias.asname or alias.name for alias in node.names if alias.name != "*"
        )

    def visit_Global(self, node: ast.Global) -> None:
        self.globals.update(node.names)

    def visit_Nonlocal(self, node: ast.Nonlocal) -> None:
        self.nonlocals.update(node.names)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.names.add(node.name)
        self._visit_definition_expressions(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.names.add(node.name)
        self._visit_definition_expressions(node)

    def _visit_definition_expressions(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef
    ) -> None:
        for expression in [
            *node.decorator_list,
            *node.args.defaults,
            *(item for item in node.args.kw_defaults if item is not None),
        ]:
            self.visit(expression)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.names.add(node.name)
        for expression in [*node.decorator_list, *node.bases, *node.keywords]:
            self.visit(expression)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        for expression in [*node.args.defaults, *node.args.kw_defaults]:
            if expression is not None:
                self.visit(expression)

    def visit_ListComp(self, node: ast.ListComp) -> None:
        self._visit_comprehension(node.generators, [node.elt])

    def visit_SetComp(self, node: ast.SetComp) -> None:
        self._visit_comprehension(node.generators, [node.elt])

    def visit_GeneratorExp(self, node: ast.GeneratorExp) -> None:
        self._visit_comprehension(node.generators, [node.elt])

    def visit_DictComp(self, node: ast.DictComp) -> None:
        self._visit_comprehension(node.generators, [node.key, node.value])

    def _visit_comprehension(
        self, generators: list[ast.comprehension], result: list[ast.expr]
    ) -> None:
        for generator in generators:
            self.visit(generator.iter)
            for condition in generator.ifs:
                self.visit(condition)
        for expression in result:
            self.visit(expression)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name:
            self.names.add(node.name)
        if node.type:
            self.visit(node.type)
        for child in node.body:
            self.visit(child)

    def visit_NamedExpr(self, node: ast.NamedExpr) -> None:
        self.visit(node.value)
        if isinstance(node.target, ast.Name):
            self.stores.add(node.target.id)

    def visit_MatchAs(self, node: ast.MatchAs) -> None:
        if node.name:
            self.names.add(node.name)
        if node.pattern:
            self.visit(node.pattern)

    def visit_MatchStar(self, node: ast.MatchStar) -> None:
        if node.name:
            self.names.add(node.name)

    def visit_MatchMapping(self, node: ast.MatchMapping) -> None:
        if node.rest:
            self.names.add(node.rest)
        self.generic_visit(node)

    @property
    def shadowed_names(self) -> set[str]:
        imported_and_rebound = self.imports & self.stores
        return (
            (self.names | self.stores) - self.globals - self.imports
        ) | imported_and_rebound


class _ModuleBindings(ast.NodeVisitor):
    """Find module assignments that make a same-named indexed function uncertain."""

    def __init__(self, tree: ast.Module) -> None:
        self.names: set[str] = set()
        self.visit(tree)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_definition_expressions(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_definition_expressions(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        for expression in [*node.decorator_list, *node.bases, *node.keywords]:
            self.visit(expression)

    @staticmethod
    def _definition_arguments(
        node: ast.FunctionDef | ast.AsyncFunctionDef,
    ) -> list[ast.expr]:
        return [
            *node.decorator_list,
            *node.args.defaults,
            *(item for item in node.args.kw_defaults if item is not None),
        ]

    def _visit_definition_expressions(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef
    ) -> None:
        for expression in self._definition_arguments(node):
            self.visit(expression)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.names.add(node.id)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name:
            self.names.add(node.name)
        if node.type:
            self.visit(node.type)
        for child in node.body:
            self.visit(child)

    def visit_NamedExpr(self, node: ast.NamedExpr) -> None:
        self.visit(node.value)
        if isinstance(node.target, ast.Name):
            self.names.add(node.target.id)

    def visit_MatchAs(self, node: ast.MatchAs) -> None:
        if node.name:
            self.names.add(node.name)
        if node.pattern:
            self.visit(node.pattern)

    def visit_MatchStar(self, node: ast.MatchStar) -> None:
        if node.name:
            self.names.add(node.name)

    def visit_MatchMapping(self, node: ast.MatchMapping) -> None:
        if node.rest:
            self.names.add(node.rest)
        self.generic_visit(node)


class _ClassBindings(ast.NodeVisitor):
    """Collect names local to a class body without entering nested scopes."""

    def __init__(self, node: ast.ClassDef) -> None:
        self.names: set[str] = set()
        for child in node.body:
            self.visit(child)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.names.add(node.id)

    def visit_Import(self, node: ast.Import) -> None:
        self.names.update(
            alias.asname or alias.name.split(".")[0] for alias in node.names
        )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self.names.update(
            alias.asname or alias.name for alias in node.names if alias.name != "*"
        )

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.names.add(node.name)
        self._visit_definition_expressions(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.names.add(node.name)
        self._visit_definition_expressions(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.names.add(node.name)
        for expression in [*node.decorator_list, *node.bases, *node.keywords]:
            self.visit(expression)

    def _visit_definition_expressions(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef
    ) -> None:
        for expression in [
            *node.decorator_list,
            *node.args.defaults,
            *(item for item in node.args.kw_defaults if item is not None),
        ]:
            self.visit(expression)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        for expression in [*node.args.defaults, *node.args.kw_defaults]:
            if expression is not None:
                self.visit(expression)

    def visit_ListComp(self, node: ast.ListComp) -> None:
        self._visit_comprehension(node.generators, [node.elt])

    def visit_SetComp(self, node: ast.SetComp) -> None:
        self._visit_comprehension(node.generators, [node.elt])

    def visit_GeneratorExp(self, node: ast.GeneratorExp) -> None:
        self._visit_comprehension(node.generators, [node.elt])

    def visit_DictComp(self, node: ast.DictComp) -> None:
        self._visit_comprehension(node.generators, [node.key, node.value])

    def _visit_comprehension(
        self, generators: list[ast.comprehension], result: list[ast.expr]
    ) -> None:
        for generator in generators:
            self.visit(generator.iter)
            for condition in generator.ifs:
                self.visit(condition)
        for expression in result:
            self.visit(expression)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name:
            self.names.add(node.name)
        if node.type:
            self.visit(node.type)
        for child in node.body:
            self.visit(child)

    def visit_NamedExpr(self, node: ast.NamedExpr) -> None:
        self.visit(node.value)
        if isinstance(node.target, ast.Name):
            self.names.add(node.target.id)

    def visit_MatchAs(self, node: ast.MatchAs) -> None:
        if node.name:
            self.names.add(node.name)
        if node.pattern:
            self.visit(node.pattern)

    def visit_MatchStar(self, node: ast.MatchStar) -> None:
        if node.name:
            self.names.add(node.name)

    def visit_MatchMapping(self, node: ast.MatchMapping) -> None:
        if node.rest:
            self.names.add(node.rest)
        self.generic_visit(node)


class _CallCollector(ast.NodeVisitor):
    def __init__(
        self,
        path: str,
        symbol_ids: dict[int, str],
        source: str,
        function_bindings: dict[int, tuple[set[str], set[str], set[str]]],
        module_shadowed: set[str],
    ) -> None:
        self.path = path
        self.symbol_ids = symbol_ids
        self.source = source
        self.function_bindings = function_bindings
        self.module_shadowed = module_shadowed
        self.scope: list[str] = []
        self.symbol_stack: list[str] = []
        self.binding_stack: list[tuple[set[str], set[str], set[str]]] = []
        self.comprehension_bindings: list[set[str]] = []
        self.class_bindings: set[str] | None = None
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
        bindings = self.function_bindings.get(id(node), (set(), set(), set()))
        self.binding_stack.append(bindings)
        if symbol_id:
            self.symbol_stack.append(symbol_id)
        class_bindings = self.class_bindings
        self.class_bindings = None
        for child in node.body:
            self.visit(child)
        self.class_bindings = class_bindings
        if symbol_id:
            self.symbol_stack.pop()
        self.binding_stack.pop()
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
        class_bindings = self.class_bindings
        self.class_bindings = _ClassBindings(node).names
        self.scope.append(node.name)
        for child in node.body:
            self.visit(child)
        self.scope.pop()
        self.class_bindings = class_bindings

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        for default in [*node.args.defaults, *node.args.kw_defaults]:
            if default is not None:
                self.visit(default)
        arguments = {
            arg.arg
            for arg in [
                *node.args.posonlyargs,
                *node.args.args,
                *node.args.kwonlyargs,
                *([node.args.vararg] if node.args.vararg else []),
                *([node.args.kwarg] if node.args.kwarg else []),
            ]
        }
        self.binding_stack.append((arguments, set(), set()))
        class_bindings = self.class_bindings
        self.class_bindings = None
        self.visit(node.body)
        self.class_bindings = class_bindings
        self.binding_stack.pop()

    def visit_ListComp(self, node: ast.ListComp) -> None:
        self._visit_comprehension(node.generators, [node.elt])

    def visit_SetComp(self, node: ast.SetComp) -> None:
        self._visit_comprehension(node.generators, [node.elt])

    def visit_GeneratorExp(self, node: ast.GeneratorExp) -> None:
        self._visit_comprehension(node.generators, [node.elt])

    def visit_DictComp(self, node: ast.DictComp) -> None:
        self._visit_comprehension(node.generators, [node.key, node.value])

    def _visit_comprehension(
        self, generators: list[ast.comprehension], result: list[ast.expr]
    ) -> None:
        class_bindings = self.class_bindings
        for index, generator in enumerate(generators):
            self.visit(generator.iter)
            if index == 0:
                self.comprehension_bindings.append(set())
                self.class_bindings = None
            self.comprehension_bindings[-1].update(
                node.id
                for node in ast.walk(generator.target)
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
            )
            for condition in generator.ifs:
                self.visit(condition)
        for expression in result:
            self.visit(expression)
        self.comprehension_bindings.pop()
        self.class_bindings = class_bindings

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
                    "_shadowed": sorted(self._shadowed_names()),
                    "call_source": (
                        ast.get_source_segment(self.source, node) or ast.unparse(node)
                    ).strip(),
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

    def _shadowed_names(self) -> set[str]:
        local_names: set[str] = set()
        local_imports: set[str] = set()
        for names, imports, globals_ in self.binding_stack:
            local_names.difference_update(globals_ | imports)
            local_imports.difference_update(globals_ | names)
            local_imports.update(imports - names)
            local_names.update(names)
        for names in self.comprehension_bindings:
            local_imports.difference_update(names)
            local_names.update(names)
        if self.class_bindings is not None:
            local_imports.difference_update(self.class_bindings)
            local_names.update(self.class_bindings)
        return (self.module_shadowed - local_imports) | local_names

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
    function_bindings = {}
    global_writes: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            bindings = _FunctionBindings(node)
            function_bindings[id(node)] = (
                bindings.shadowed_names,
                bindings.imports,
                bindings.globals,
            )
            global_writes.update(bindings.globals & bindings.stores)
    module_shadowed = _ModuleBindings(tree).names
    module_shadowed.update(global_writes)
    call_collector = _CallCollector(
        path,
        symbol_collector.node_ids,
        source,
        function_bindings,
        module_shadowed,
    )
    call_collector.visit(tree)
    for ref in call_collector.references:
        ref["source"] = lines[ref["line"] - 1].strip()
        if ref["kind"] == "call":
            ref["call_source"] = ref.get("call_source") or ref["source"]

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
        "source": (
            source
            if not any(
                symbol["kind"] in {"function", "class"}
                for symbol in symbol_collector.symbols
            )
            else ""
        ),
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


def _rust_module_name(
    relative: Path, root_name: str, *, has_library_root: bool = False
) -> str:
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
    if (
        module_parts
        and module_parts[-1] in {"lib", "main", "mod"}
        and not (module_parts == ["main"] and has_library_root)
    ):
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
        r"(?m)(?:^|(?<=[{;}]))[ \t]*"
        r"(?P<declaration>(?:pub(?:\([^)]*\))?\s+)?"
        r"(?:(?:async|unsafe|const|extern\s+\"[^\"]+\")\s+)*"
        r"fn\s+(?P<name>[A-Za-z_]\w*)\b[^;{]*)(?P<terminator>[;{])"
    )
    functions: list[tuple[dict[str, Any], int, int]] = []
    for match in function_pattern.finditer(source):
        name = match.group("name")
        terminator = match.group("terminator")
        declaration_start = match.start("declaration")
        opening = (
            source.find("{", declaration_start, match.end())
            if terminator == "{"
            else -1
        )
        owner_candidates = [
            (start, end, owner)
            for start, end, owner in ranges
            if start < declaration_start < end
        ]
        owner_candidates.extend(
            (start, end, owner)
            for start, end, owner, _, _ in implementations
            if start < declaration_start < end
        )
        owner = max(owner_candidates, default=(0, 0, ""), key=lambda item: item[0])[2]
        qualname = f"{owner}.{name}" if owner else name
        line = source.count("\n", 0, declaration_start) + 1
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
            "source": source[declaration_start:end].rstrip(),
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

    use_pattern = re.compile(
        r"(?m)^\s*(?:pub(?:\([^)]*\))?\s+)?"
        r"(?P<keyword>use)\s+(?P<path>[^;]+);"
    )
    for match in use_pattern.finditer(source):
        line = source.count("\n", 0, match.start("keyword")) + 1
        path_text = match.group("path").strip()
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
            item.pop("symbol", None)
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
            scoped_imports = [
                item for item in module["imports"] if item["scope"] == scope_name
            ]
            for item in scoped_imports:
                imported_as = (
                    item["alias"] or item["name"] or item["module"].split(".")[0]
                )
                if imported_as == name and item["name"] != "*":
                    if item["statement"] == "import":
                        return f"module:{item['module']}:{'alias' if item['alias'] else 'root'}"
                    if item["module"] and item["name"]:
                        imported_module = f"{item['module']}.{item['name']}"
                        if imported_module in module_by_name:
                            return f"module:{imported_module}:alias"
                        return f"symbol:{item['module']}:{item['name']}"
                    return f"module:{item['module']}:alias"
            if any(
                item["statement"] == "from" and item["name"] == "*"
                for item in scoped_imports
            ):
                return "wildcard"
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
        symbol_references = []
        references = [*module["references"], *module.get("symbol_references", [])]
        for reference in references:
            target_name = reference["target"]
            shadowed = set(reference.pop("_shadowed", []))
            from_symbol = symbols_by_id.get(reference["from"])
            scope = from_symbol["qualname"] if from_symbol else None
            target_id: str | None = None
            confidence = (
                reference["confidence"]
                if reference["confidence"] == "heuristic"
                else "static"
            )
            reference["to"] = None
            reference["resolved"] = False

            parts = target_name.split(".")
            # A local parameter or assignment takes precedence over an import or
            # module symbol with the same name. Keep self/cls calls available to
            # the existing labeled method heuristic below.
            blocked = parts[0] in shadowed and parts[0] not in {"self", "cls"}
            imported = None if blocked else resolve_import(module, scope, parts[0])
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

            if target_id is None and len(parts) == 1 and not blocked and not imported:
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

            if target_id is None and len(parts) > 1 and not imported and not blocked:
                candidates = resolve_symbol(module["name"], target_name)
                if len(candidates) == 1:
                    target_id = candidates[0]["id"]

            if target_id is not None:
                target_symbol = symbols_by_id[target_id]
                if (
                    reference["kind"] == "reference"
                    and target_symbol["kind"] != "config"
                ):
                    reference["to"] = target_id
                    reference["resolved"] = True
                    reference["confidence"] = confidence
                    symbol_references.append(reference)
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
        module["symbol_references"] = symbol_references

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
            return state["object_aliases"][dotted]
        parts = dotted.split(".")
        if parts[0] in state["module_aliases"] and len(parts) > 1:
            candidate = f"{state['module_aliases'][parts[0]]}:{'.'.join(parts[1:])}"
            return candidate if candidate in route_objects else None
        if parts[0] in state["object_aliases"]:
            candidate = state["object_aliases"][parts[0]]
            return candidate if len(parts) == 1 else None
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
            parent = route_objects.get(parent_object) if parent_object else None
            if not parent:
                continue
            framework = parent["framework"]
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

    source_files = _source_files(project)
    library_roots = set()
    for path in source_files:
        relative = path.relative_to(project)
        if (
            relative.suffix == ".rs"
            and relative.stem == "lib"
            and relative.parent.name == "src"
        ):
            library_roots.add(_rust_crate_root(relative, project.name))
    modules = []
    for path in source_files:
        contents = path.read_bytes()
        modules.append(_module_for_source(path, project, contents, library_roots))
    symbols = _resolve_index(modules)
    references = [reference for module in modules for reference in module["references"]]
    symbol_references = [
        reference
        for module in modules
        for reference in module.get("symbol_references", [])
    ]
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
        "symbol_references": symbol_references,
        "routes": extract_routes(project, modules),
        "database_map": {
            **extract_database_map(project),
            "project": project.name,
        },
    }


def _normalise_source_path(path: object) -> str:
    """Normalise serialized paths before comparing them with filesystem paths."""
    return str(path or "").replace("\\", "/").lstrip("./")


def _incremental_failure_module(
    path: Path,
    project: Path,
    contents: bytes,
    error: Exception,
    library_roots: set[str],
) -> dict[str, Any]:
    """Build a visible module record when an unexpected parser error occurs."""
    relative = path.relative_to(project)
    if path.suffix == ".py":
        module_name = _module_name(relative, project.name)
        language: str | None = None
    else:
        crate_root = _rust_crate_root(relative, project.name)
        module_name = _rust_module_name(
            relative,
            project.name,
            has_library_root=crate_root in library_roots,
        )
        language = "rust"
    record: dict[str, Any] = {
        "id": module_name,
        "name": module_name,
        "path": relative.as_posix(),
        "imports": [],
        "symbols": [],
        "references": [],
        "error": f"{type(error).__name__}: {error}",
        "content_hash": _content_hash(contents),
    }
    if language:
        record["language"] = language
    return record


def _read_atlas_index(atlas: str | Path) -> tuple[Path, Path, dict[str, Any]]:
    """Resolve an Atlas directory or JSON file and load its serialized index."""
    atlas_path = Path(atlas).expanduser().resolve()
    if atlas_path.is_dir():
        index_path = atlas_path / "index.json"
        output = atlas_path
    elif atlas_path.suffix.lower() == ".json" or atlas_path.name == "index.json":
        index_path = atlas_path
        output = atlas_path.parent
    else:
        raise ValueError(f"Atlas directory or index.json does not exist: {atlas_path}")
    try:
        serialized = json.loads(index_path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise FileNotFoundError(f"Atlas index does not exist: {index_path}") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"Atlas index is not valid JSON: {index_path}") from error
    if not isinstance(serialized, dict):
        raise TypeError(f"Atlas index must contain a JSON object: {index_path}")
    if not isinstance(serialized.get("modules"), list):
        raise TypeError(f"Atlas index has no modules list: {index_path}")
    return index_path, output, serialized


def _write_incremental_artifacts(
    index_path: Path, output: Path, project: Path, data: dict[str, Any]
) -> None:
    """Refresh small Atlas sidecar files after updating ``index.json``."""
    # These artifacts are useful to an existing offline Atlas, while keeping
    # failures in optional renderers from preventing the index itself being
    # persisted.
    try:
        (output / "source_root.txt").write_text(
            f"{data['source_root']}\n", encoding="utf-8"
        )
    except (OSError, KeyError):
        pass
    try:
        (output / "database_map.json").write_text(
            json.dumps(data["database_map"], indent=2) + "\n", encoding="utf-8"
        )
    except (OSError, KeyError, TypeError):
        pass

    try:
        from .architecture import build_graph
        from .architecture.render import render_html, render_mermaid, render_svg

        architecture = build_graph(data)
        data["architecture"] = architecture
        for extension, render in (
            ("html", render_html),
            ("svg", render_svg),
            ("mmd", render_mermaid),
        ):
            contents = (
                render_html(architecture, source_root=data["source_root"])
                if extension == "html"
                else render(architecture)
            )
            (output / f"architecture.{extension}").write_text(
                contents, encoding="utf-8"
            )
    except (OSError, KeyError, TypeError, ValueError):
        pass

    try:
        from .database_map_render import render_html as render_database_map_html
        from .database_map_render import render_mermaid as render_database_map_mermaid

        for extension, contents in (
            (
                "html",
                render_database_map_html(data["database_map"], data["source_root"]),
            ),
            ("mmd", render_database_map_mermaid(data["database_map"])),
        ):
            (output / f"database_map.{extension}").write_text(
                contents, encoding="utf-8"
            )
    except (OSError, KeyError, TypeError, ValueError):
        pass


def incremental_index(
    root: str | Path,
    atlas: str | Path,
    *,
    force: bool = False,
    paths: list[str | Path] | None = None,
) -> dict[str, Any]:
    """Update an existing Atlas index by reparsing only changed source files.

    ``atlas`` may name either an Atlas directory or its ``index.json`` file.
    ``paths`` optionally limits scanning and deletion detection to project-relative
    files or directories. With no paths, the whole project is refreshed.
    File fingerprints are stored on each module during a full scan. Older
    indexes without fingerprints are safely upgraded by reparsing those
    modules once. A parse failure leaves an existing valid module untouched so
    callers can continue using the last known-good symbol graph.
    """
    from .database_map import extract_database_map

    project = Path(root).expanduser().resolve()
    if not project.is_dir():
        raise ValueError(f"project directory does not exist: {project}")
    scopes = _normalise_incremental_paths(project, paths)
    index_path, output, data = _read_atlas_index(atlas)

    existing_modules: list[dict[str, Any]] = [
        module for module in data["modules"] if isinstance(module, dict)
    ]
    if "symbol_references" not in data or any(
        "symbol_references" not in module for module in existing_modules
    ):
        scopes = None
        force = True

    existing_by_path: dict[str, dict[str, Any]] = {}
    for module in existing_modules:
        path = _normalise_source_path(module.get("path"))
        if path:
            existing_by_path.setdefault(path, module)

    source_files = _source_files_in_scopes(project, scopes)
    library_roots = _rust_library_roots(project, source_files, project.name)
    current_paths = {
        path.relative_to(project).as_posix(): path for path in source_files
    }
    selected_existing = {
        path: module
        for path, module in existing_by_path.items()
        if _is_in_incremental_scope(path, scopes)
    }
    modules: list[dict[str, Any]] = [
        dict(module)
        for path, module in existing_by_path.items()
        if path not in selected_existing
    ]
    failed_files: list[str] = []
    deleted_files = sorted(set(selected_existing) - set(current_paths))
    changed_paths: list[str] = []
    changed_status: dict[str, str] = {path: "deleted" for path in deleted_files}
    updated = skipped = failed = 0

    for relative_path, path in current_paths.items():
        old = selected_existing.get(relative_path)
        try:
            contents = path.read_bytes()
            fingerprint = _content_hash(contents)
        except OSError as error:
            failed += 1
            failed_files.append(relative_path)
            changed_paths.append(relative_path)
            changed_status[relative_path] = "modified" if old else "added"
            if old is not None:
                module = dict(old)
            else:
                module = _incremental_failure_module(
                    path, project, b"", error, library_roots
                )
            modules.append(module)
            continue

        changed = force or old is None or old.get("content_hash") != fingerprint
        if not changed:
            module = dict(old)
            skipped += 1
            modules.append(module)
            continue

        status = "added" if old is None else "modified"
        changed_paths.append(relative_path)
        changed_status[relative_path] = status
        try:
            module = _module_for_source(path, project, contents, library_roots)
        except (OSError, SyntaxError, TypeError, UnicodeError, ValueError) as error:
            module = _incremental_failure_module(
                path, project, contents, error, library_roots
            )

        if module.get("error"):
            failed += 1
            failed_files.append(relative_path)
            # Keep a last known-good record when reparsing an existing module
            # fails. New files retain their parse-error record for visibility.
            if old is not None and not old.get("error"):
                module = dict(old)
            elif old is not None and old.get("error"):
                # Refresh an already-erroring module so its message and hash
                # correspond to the latest source.
                module["content_hash"] = fingerprint
        else:
            updated += 1
        modules.append(module)

    # Keep module order deterministic and discard stale records for deleted
    # files. The resolver below rebuilds all flattened symbol/reference edges.
    modules.sort(key=lambda module: _normalise_source_path(module.get("path")))
    for module in modules:
        module.setdefault("id", module.get("name") or module.get("path", ""))
        module.setdefault("name", module["id"])
        module["path"] = _normalise_source_path(module.get("path"))
        module.setdefault("imports", [])
        module.setdefault("symbols", [])
        module.setdefault("references", [])
        module["package"] = module["name"].split(".", 1)[0]

    symbols = _resolve_index(modules)
    references = [
        reference for module in modules for reference in module.get("references", [])
    ]
    symbol_references = [
        reference
        for module in modules
        for reference in module.get("symbol_references", [])
    ]

    revision, git_changed_files = _git_context(project)
    revision = revision or data.get("git_revision")
    git_changed_by_path = {
        _normalise_source_path(item.get("path")): item.get("status")
        for item in git_changed_files
        if isinstance(item, dict) and item.get("path")
    }
    for module in modules:
        module["change_status"] = git_changed_by_path.get(module["path"])
        module["changed"] = module["change_status"] is not None

    for path in deleted_files:
        if path not in changed_paths:
            changed_paths.append(path)
    changed_paths = sorted(set(changed_paths))
    changed_file_details = [
        {"path": path, "status": changed_status.get(path, "modified")}
        for path in changed_paths
    ]

    try:
        routes = extract_routes(project, modules)
    except (OSError, TypeError, ValueError, KeyError, AttributeError):
        routes = data.get("routes", [])
    try:
        database_map = {
            **extract_database_map(project),
            "project": project.name,
        }
    except (OSError, TypeError, ValueError, KeyError, AttributeError):
        database_map = data.get("database_map", {"project": project.name})

    summary: dict[str, Any] = {
        "updated": updated,
        "skipped": skipped,
        "failed": failed,
        "deleted": len(deleted_files),
        "changed_files": changed_paths,
        "failed_files": sorted(set(failed_files)),
        "deleted_files": deleted_files,
        "changed_file_details": changed_file_details,
    }
    data.update(
        {
            "version": data.get("version", 1),
            "root": project.name,
            "git_revision": revision,
            # Incremental callers need paths changed since the saved index.
            # Git's status records remain available under git_changed_files.
            "changed_files": changed_paths,
            "git_changed_files": git_changed_files,
            "modules": modules,
            "symbols": symbols,
            "references": references,
            "symbol_references": symbol_references,
            "routes": routes,
            "database_map": database_map,
            "incremental": summary,
            "last_incremental_update": datetime.now(timezone.utc)
            .isoformat()
            .replace("+00:00", "Z"),
        }
    )
    # Flat aliases keep the API convenient for scripts and the CLI while the
    # nested summary remains stable for consumers that prefer namespacing.
    data.update(
        {
            "updated": updated,
            "skipped": skipped,
            "failed": failed,
            "deleted": len(deleted_files),
            "failed_files": summary["failed_files"],
            "deleted_files": deleted_files,
            "changed_file_details": changed_file_details,
            "incremental_changed_files": changed_paths,
        }
    )
    data["source_root"] = Path(os.path.relpath(project, output)).as_posix()

    # Refresh TODO and architecture snapshots when their optional providers
    # are available. Existing data remains usable if either provider fails.
    try:
        from atlas.todo_browser import scan_todos

        todos = scan_todos(project, index=data)
        todos.pop("sources", None)
        data["todos"] = todos
    except (OSError, TypeError, ValueError, KeyError, AttributeError, ImportError):
        data.setdefault("todos", data.get("todos", {}))
    try:
        from .architecture import build_graph

        data["architecture"] = build_graph(data)
    except (OSError, TypeError, ValueError, KeyError, AttributeError, ImportError):
        data.setdefault("architecture", data.get("architecture", {}))

    index_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = index_path.with_name(f".{index_path.name}.tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(index_path)
    _write_incremental_artifacts(index_path, output, project, data)
    return data


# Compatibility names used by integrations that called the update operation
# before it was given a single public API name.
incremental_scan = incremental_index
update_index = incremental_index


def scan(root: str | Path, out: str | Path) -> dict[str, Any]:
    from atlas.todo_browser import scan_todos

    from .architecture import build_graph
    from .architecture.render import render_html, render_mermaid, render_svg
    from .database_map_render import render_html as render_database_map_html
    from .database_map_render import render_mermaid as render_database_map_mermaid

    project = Path(root).expanduser().resolve()
    output = Path(out).expanduser().resolve()
    data = index_project(project)
    todos = scan_todos(project, index=data)
    # Each result already carries its source context; avoid serialising whole
    # TODO-containing files a second time in the Atlas index snapshot.
    todos.pop("sources", None)
    data["todos"] = todos
    data["architecture"] = build_graph(data)
    data["source_root"] = Path(os.path.relpath(project, output)).as_posix()
    output.mkdir(parents=True, exist_ok=True)
    (output / "index.json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf-8"
    )
    (output / "source_root.txt").write_text(
        data["source_root"] + "\n", encoding="utf-8"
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
        contents = (
            render_html(data["architecture"], source_root=data["source_root"])
            if extension == "html"
            else render(data["architecture"])
        )
        (output / f"architecture.{extension}").write_text(contents, encoding="utf-8")
    for extension, contents in (
        ("html", render_database_map_html(data["database_map"], data["source_root"])),
        ("mmd", render_database_map_mermaid(data["database_map"])),
    ):
        (output / f"database_map.{extension}").write_text(contents, encoding="utf-8")
    return data
