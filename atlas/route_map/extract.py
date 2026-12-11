"""无需导入业务代码的 FastAPI 路由静态提取。"""

from __future__ import annotations

import ast
import tokenize
from pathlib import Path
from typing import Any

_METHODS = {"get", "post", "put", "patch", "delete", "options", "head", "trace"}
_SKIP = {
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
_UNKNOWN = object()


def _dotted(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


def _keyword(call: ast.Call, name: str) -> ast.AST | None:
    return next((item.value for item in call.keywords if item.arg == name), None)


def _module_name(relative: Path, root_name: str) -> str:
    parts = list(relative.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join([root_name, *parts]) if parts else root_name


def _import_module(module: str | None, level: int, current: str, is_init: bool) -> str:
    if not level:
        return module or ""
    package = current if is_init else current.rpartition(".")[0]
    parts = package.split(".") if package else []
    parts = parts[: max(1, len(parts) - level + 1)]
    if module:
        parts.extend(module.split("."))
    return ".".join(parts)


def _join(prefixes: list[str], path: str) -> str:
    pieces = [prefix.strip("/") for prefix in prefixes if prefix.strip("/")]
    if path == "":
        return "/" + "/".join(pieces) if pieces else ""
    pieces.append(path.lstrip("/"))
    result = "/".join(pieces)
    return "/" + result if result else "/"


def scan_routes(
    project: str | Path, *, source_paths: set[str] | None = None
) -> dict[str, Any]:
    """提取 FastAPI 声明并标记无法静态确认的地址；绝不导入业务模块。"""
    root = Path(project).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"项目目录不存在：{root}")

    sources: dict[str, str] = {}
    states: dict[str, dict[str, Any]] = {}
    pending: list[dict[str, Any]] = []
    python_files = sorted(
        path
        for path in root.rglob("*.py")
        if (source_paths is None or path.relative_to(root).as_posix() in source_paths)
        if not any(part in _SKIP for part in path.relative_to(root).parts)
    )
    for path in python_files:
        relative = path.relative_to(root).as_posix()
        try:
            with tokenize.open(path) as stream:
                source = stream.read()
            sources[relative] = source
            tree = ast.parse(source, filename=relative)
        except (OSError, SyntaxError, UnicodeError) as error:
            pending.append(
                {
                    "kind": "源码",
                    "reason": "源码无法解析，请检查文件内容和编码。",
                    "expression": str(error),
                    "source_path": relative,
                    "lineno": getattr(error, "lineno", None) or 1,
                }
            )
            continue
        module = _module_name(path.relative_to(root), root.name)
        state: dict[str, Any] = {
            "module": module,
            "is_init": path.name == "__init__.py",
            "tree": tree,
            "source_path": relative,
            "frameworks": {},
            "module_aliases": {},
            "object_aliases": {},
        }
        states[module] = state

    # Resolve framework imports and ordinary local imports without executing them.
    def literal_value(node: ast.AST | None, constants: dict[str, Any]) -> Any:
        if isinstance(node, ast.Constant) and isinstance(
            node.value, (str, int, float, bool, type(None))
        ):
            return node.value
        if isinstance(node, ast.Name):
            return constants.get(node.id, _UNKNOWN)
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            values = [literal_value(value, constants) for value in node.elts]
            if all(value is not _UNKNOWN for value in values):
                return values
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left = literal_value(node.left, constants)
            right = literal_value(node.right, constants)
            if isinstance(left, str) and isinstance(right, str):
                return left + right
        return _UNKNOWN

    for state in states.values():
        state["constants"] = {}
        assignments = [
            node
            for node in state["tree"].body
            if isinstance(node, (ast.Assign, ast.AnnAssign))
        ]
        for _ in range(len(assignments) + 1):
            changed = False
            for statement in assignments:
                value = literal_value(statement.value, state["constants"])
                if value is _UNKNOWN:
                    continue
                targets = (
                    statement.targets
                    if isinstance(statement, ast.Assign)
                    else [statement.target]
                )
                for target in targets:
                    if (
                        isinstance(target, ast.Name)
                        and state["constants"].get(target.id, _UNKNOWN) != value
                    ):
                        state["constants"][target.id] = value
                        changed = True
            if not changed:
                break

    def static_string(state: dict[str, Any], node: ast.AST | None) -> str | None:
        value = literal_value(node, state["constants"])
        return value if isinstance(value, str) else None

    def static_strings(state: dict[str, Any], node: ast.AST | None) -> list[str] | None:
        value = literal_value(node, state["constants"])
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            return list(dict.fromkeys(value))
        return None

    for state in states.values():
        for node in ast.walk(state["tree"]):
            if isinstance(node, ast.ImportFrom):
                imported_module = _import_module(
                    node.module, node.level, state["module"], state["is_init"]
                )
                for alias in node.names:
                    local = alias.asname or alias.name
                    framework = (
                        ("app", "fastapi")
                        if node.module == "fastapi" and alias.name == "FastAPI"
                        else ("router", "fastapi")
                        if node.module in {"fastapi", "fastapi.routing"}
                        and alias.name == "APIRouter"
                        else None
                    )
                    if framework:
                        state["frameworks"][local] = framework
                    elif node.module is None:
                        target = (
                            f"{imported_module}.{alias.name}"
                            if imported_module
                            else alias.name
                        )
                        state["module_aliases"][local] = target
                    else:
                        state["object_aliases"][local] = (imported_module, alias.name)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "fastapi":
                        state["frameworks"][alias.asname or "fastapi"] = (
                            "module",
                            "fastapi",
                        )
                    if alias.asname:
                        state["module_aliases"][alias.asname] = alias.name
                    else:
                        state["module_aliases"][alias.name.split(".")[0]] = (
                            alias.name.split(".")[0]
                        )

    def resolve_module(name: str) -> str:
        if name in states:
            return name
        matches = [candidate for candidate in states if candidate.endswith("." + name)]
        return matches[0] if len(matches) == 1 else name

    for state in states.values():
        state["module_aliases"] = {
            alias: resolve_module(target)
            for alias, target in state["module_aliases"].items()
        }
        state["object_aliases"] = {
            alias: (resolve_module(target_module), target_name)
            for alias, (target_module, target_name) in state["object_aliases"].items()
        }

    objects: dict[str, dict[str, Any]] = {}

    def imported_object(
        module: str, name: str, seen: frozenset[str] = frozenset()
    ) -> str | None:
        object_id = f"{module}:{name}"
        if object_id in objects:
            return object_id
        if object_id in seen or module not in states:
            return None
        alias = states[module]["object_aliases"].get(name)
        if alias:
            return imported_object(alias[0], alias[1], seen | {object_id})
        return None

    def constructor(module: str, expression: str | None) -> tuple[str, str] | None:
        if not expression:
            return None
        state = states[module]
        kind = state["frameworks"].get(expression)
        if kind:
            return kind
        parts = expression.split(".")
        if len(parts) == 2 and parts[0] in state["frameworks"]:
            framework_kind, framework = state["frameworks"][parts[0]]
            if framework_kind == "module" and framework == "fastapi":
                if parts[1] == "FastAPI":
                    return ("app", "fastapi")
                if parts[1] == "APIRouter":
                    return ("router", "fastapi")
        return None

    # Discover module-level app/router objects and their simple aliases.
    for module, state in states.items():
        for statement in state["tree"].body:
            if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
                continue
            value = statement.value
            targets = (
                statement.targets
                if isinstance(statement, ast.Assign)
                else [statement.target]
            )
            if isinstance(value, ast.Call):
                kind = constructor(module, _dotted(value.func))
                if kind:
                    prefix_node = (
                        _keyword(value, "prefix") if kind[0] == "router" else None
                    )
                    tags_node = _keyword(value, "tags") if kind[0] == "router" else None
                    for target in targets:
                        if isinstance(target, ast.Name):
                            object_id = f"{module}:{target.id}"
                            objects[object_id] = {
                                "framework": kind[1],
                                "kind": kind[0],
                                "module": module,
                                "name": target.id,
                                "prefix": static_string(state, prefix_node),
                                "prefix_expression": ast.unparse(prefix_node)
                                if prefix_node is not None
                                and static_string(state, prefix_node) is None
                                else None,
                                "tags": static_strings(state, tags_node) or [],
                                "tags_dynamic": tags_node is not None
                                and static_strings(state, tags_node) is None,
                            }
                            state["object_aliases"][target.id] = (module, target.id)
                            if objects[object_id]["prefix_expression"]:
                                pending.append(
                                    {
                                        "kind": "动态前缀",
                                        "reason": "APIRouter 前缀不是字面量，无法确认完整路径。",
                                        "expression": objects[object_id][
                                            "prefix_expression"
                                        ],
                                        "source_path": state["source_path"],
                                        "lineno": value.lineno,
                                    }
                                )
                            if objects[object_id]["tags_dynamic"]:
                                pending.append(
                                    {
                                        "kind": "动态标签",
                                        "reason": "APIRouter 标签无法静态解析。",
                                        "expression": ast.unparse(tags_node),
                                        "source_path": state["source_path"],
                                        "lineno": value.lineno,
                                    }
                                )
                elif _dotted(value.func) and _dotted(value.func) not in {
                    "str",
                    "list",
                    "tuple",
                    "set",
                    "dict",
                }:
                    # A possible factory-assigned router/app remains an explicit review item
                    # if it is later mounted; the mount itself supplies the concrete evidence.
                    pass
            elif isinstance(value, ast.Name):
                for target in targets:
                    if isinstance(target, ast.Name):
                        state["object_aliases"][target.id] = (module, value.id)

    # Resolve imported and chained local router aliases after every module is known.
    def resolve_object(
        module: str, node: ast.AST | None, seen: frozenset[str] = frozenset()
    ) -> str | None:
        dotted = _dotted(node)
        if not dotted:
            return None
        state = states[module]
        if dotted in state["object_aliases"]:
            target_module, target_name = state["object_aliases"][dotted]
            key = f"{target_module}:{target_name}"
            if key in seen:
                return None
            if key in objects:
                return key
            alias_state = states.get(target_module)
            if not alias_state:
                return None
            alias = alias_state["object_aliases"].get(target_name)
            if alias:
                return resolve_object(
                    target_module, ast.Name(id=alias[1]), seen | {key}
                )
            return None
        parts = dotted.split(".")
        if parts[0] in state["module_aliases"]:
            target_module = resolve_module(state["module_aliases"][parts[0]])
            remainder = parts[1:]
            if remainder:
                object_module = resolve_module(
                    ".".join([target_module, *remainder[:-1]])
                )
                return imported_object(object_module, remainder[-1])
        return None

    mounts: list[dict[str, Any]] = []
    for module, state in states.items():
        for node in ast.walk(state["tree"]):
            if not isinstance(node, ast.Call) or not isinstance(
                node.func, ast.Attribute
            ):
                continue
            parent_id = resolve_object(module, node.func.value)
            if not parent_id:
                continue
            parent = objects[parent_id]
            if parent["framework"] != "fastapi" or node.func.attr != "include_router":
                continue
            child_node = node.args[0] if node.args else _keyword(node, "router")
            child_id = resolve_object(module, child_node)
            if not child_id:
                pending.append(
                    {
                        "kind": "路由挂载",
                        "reason": "无法静态确认 include_router 的路由器，请人工检查挂载目标。",
                        "expression": ast.unparse(node),
                        "source_path": state["source_path"],
                        "lineno": node.lineno,
                    }
                )
                continue
            prefix_node = _keyword(node, "prefix")
            tags_node = _keyword(node, "tags")
            prefix = static_string(state, prefix_node)
            mount = {
                "parent": parent_id,
                "child": child_id,
                "prefix": prefix,
                "prefix_expression": ast.unparse(prefix_node)
                if prefix_node is not None and prefix is None
                else None,
                "tags": static_strings(state, tags_node) or [],
                "tags_dynamic": tags_node is not None
                and static_strings(state, tags_node) is None,
                "source_path": state["source_path"],
                "lineno": node.lineno,
            }
            mounts.append(mount)
            if mount["prefix_expression"]:
                pending.append(
                    {
                        "kind": "动态前缀",
                        "reason": "路由挂载前缀不是字面量，无法确认完整路径。",
                        "expression": mount["prefix_expression"],
                        "source_path": state["source_path"],
                        "lineno": node.lineno,
                    }
                )
            if mount["tags_dynamic"]:
                pending.append(
                    {
                        "kind": "动态标签",
                        "reason": "挂载标签无法静态解析。",
                        "expression": ast.unparse(tags_node),
                        "source_path": state["source_path"],
                        "lineno": node.lineno,
                    }
                )

    def chains(
        object_id: str, visiting: frozenset[str] = frozenset()
    ) -> list[tuple[list[str], list[str], bool]]:
        if object_id in visiting:
            return []
        item = objects[object_id]
        incoming = [mount for mount in mounts if mount["child"] == object_id]
        if item["kind"] == "app":
            return [([], [], True)]
        if not incoming:
            return [([], [], False)]
        result = []
        for mount in incoming:
            for prefixes, inherited_tags, anchored in chains(
                mount["parent"], visiting | {object_id}
            ):
                parts = [*prefixes]
                tags = [*inherited_tags, *mount["tags"]]
                is_anchored = (
                    anchored
                    and not mount["prefix_expression"]
                    and not item["prefix_expression"]
                )
                if mount["prefix"] is not None:
                    parts.append(mount["prefix"])
                if mount["prefix_expression"]:
                    parts.append("")
                if item["prefix"] is not None:
                    parts.append(item["prefix"])
                elif item["prefix_expression"]:
                    parts.append("")
                tags.extend(item["tags"])
                result.append((parts, tags, is_anchored))
        return result

    routes: list[dict[str, Any]] = []
    pending_keys = {
        (entry["kind"], entry["source_path"], entry["lineno"], entry.get("expression"))
        for entry in pending
    }

    def note(
        kind: str,
        reason: str,
        expression: str,
        source_path: str,
        lineno: int,
        handler_name: str | None = None,
    ) -> None:
        key = (kind, source_path, lineno, expression)
        if key in pending_keys:
            return
        pending_keys.add(key)
        entry: dict[str, Any] = {
            "kind": kind,
            "reason": reason,
            "expression": expression,
            "source_path": source_path,
            "lineno": lineno,
        }
        if handler_name:
            entry["handler_name"] = handler_name
        pending.append(entry)

    for module, state in states.items():

        def visit(
            body: list[ast.stmt],
            scope: list[str],
            module: str = module,
            state: dict[str, Any] = state,
        ) -> None:
            for node in body:
                if isinstance(node, ast.ClassDef):
                    visit(node.body, [*scope, node.name])
                    continue
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                qualname = ".".join([*scope, node.name])
                handler = f"{module}.{qualname}"
                for decorator in node.decorator_list:
                    call = decorator if isinstance(decorator, ast.Call) else None
                    function = call.func if call else decorator
                    if not isinstance(
                        function, ast.Attribute
                    ) or function.attr not in _METHODS | {"api_route"}:
                        continue
                    router_id = resolve_object(module, function.value)
                    if not router_id:
                        continue
                    router = objects[router_id]
                    path_node = (
                        call.args[0]
                        if call and call.args
                        else (_keyword(call, "path") if call else None)
                    )
                    if path_node is None and call:
                        path_node = _keyword(call, "path")
                    path = static_string(state, path_node)
                    path_expression = (
                        ast.unparse(path_node)
                        if path_node is not None and path is None
                        else None
                    )
                    methods_node = _keyword(call, "methods") if call else None
                    if function.attr in _METHODS:
                        methods = [function.attr.upper()]
                        methods_dynamic = False
                    elif methods_node is None:
                        methods, methods_dynamic = ["GET"], False
                    else:
                        values = static_strings(state, methods_node)
                        methods = (
                            [value.upper() for value in values]
                            if values is not None
                            else []
                        )
                        methods_dynamic = values is None
                    tags_node = _keyword(call, "tags") if call else None
                    route_tags = static_strings(state, tags_node)
                    tags_dynamic = tags_node is not None and route_tags is None
                    if route_tags is None:
                        route_tags = []
                    for prefixes, inherited_tags, anchored in chains(router_id):
                        complete = bool(path is not None and anchored)
                        expression_parts = [f"{prefix!r}" for prefix in prefixes]
                        if path is not None:
                            expression_parts.append(repr(path))
                        elif path_expression:
                            expression_parts.append(path_expression)
                        route: dict[str, Any] = {
                            "framework": "fastapi",
                            "methods": methods,
                            "path": _join(prefixes, path)
                            if complete and path is not None
                            else None,
                            "resolved": complete,
                            "handler": handler,
                            "handler_name": node.name,
                            "module": module,
                            "source_path": state["source_path"],
                            "lineno": node.lineno,
                            "prefixes": prefixes,
                            "path_expression": " + ".join(expression_parts)
                            if not complete and expression_parts
                            else None,
                            "tags": list(dict.fromkeys([*inherited_tags, *route_tags])),
                            "group": router["module"] + "." + router["name"],
                        }
                        routes.append(route)
                        if path_expression:
                            note(
                                "动态路径",
                                "路由路径不是字面量，无法确认接口地址。",
                                path_expression,
                                state["source_path"],
                                node.lineno,
                                node.name,
                            )
                        if not anchored:
                            note(
                                "未确认挂载",
                                "无法确认该路由器挂载到 FastAPI 应用的完整前缀，路径留待确认。",
                                router["module"] + "." + router["name"],
                                state["source_path"],
                                node.lineno,
                                node.name,
                            )
                        if methods_dynamic:
                            note(
                                "动态方法",
                                "api_route 的 methods 不是字面量，无法确认 HTTP 方法。",
                                ast.unparse(methods_node),
                                state["source_path"],
                                node.lineno,
                                node.name,
                            )
                        if tags_dynamic:
                            note(
                                "动态标签",
                                "路由标签无法静态解析。",
                                ast.unparse(tags_node),
                                state["source_path"],
                                node.lineno,
                                node.name,
                            )
                visit(node.body, [*scope, node.name])

        visit(state["tree"].body, [])

    routes.sort(
        key=lambda item: (
            item["source_path"],
            item["lineno"],
            item["methods"],
            item["path"] or item["path_expression"] or "",
        )
    )
    pending.sort(
        key=lambda item: (
            item["source_path"],
            item["lineno"] or 0,
            item["kind"],
            item["expression"],
        )
    )
    source_paths = {
        item["source_path"]
        for item in [*routes, *pending]
        if item["source_path"] in sources
    }
    return {
        "project": root.name,
        "routes": routes,
        "pending": pending,
        "sources": {path: sources[path] for path in sorted(source_paths)},
    }
