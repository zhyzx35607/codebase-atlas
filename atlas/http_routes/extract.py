from __future__ import annotations

import ast
import tokenize
from pathlib import Path
from typing import Any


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


def extract_routes(
    project: Path, modules: list[dict[str, Any]]
) -> list[dict[str, Any]]:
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
            "string_constants": {},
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

    def static_string(module_id: str, node: ast.AST | None) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            return states[module_id]["string_constants"].get(node.id)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left = static_string(module_id, node.left)
            right = static_string(module_id, node.right)
            if left is not None and right is not None:
                return left + right
        return None

    for module_id, state in states.items():
        for statement in state["tree"].body:
            if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
                continue
            value = static_string(module_id, statement.value)
            if value is None:
                continue
            targets = (
                statement.targets
                if isinstance(statement, ast.Assign)
                else [statement.target]
            )
            for target in targets:
                if isinstance(target, ast.Name):
                    state["string_constants"][target.id] = value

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
                prefix = static_string(module_id, prefix_node)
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
            if not parent_object:
                continue
            route_object = route_objects.get(parent_object)
            if route_object is None:
                continue
            framework = route_object["framework"]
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
                            "prefix": static_string(module_id, prefix_node),
                            "prefix_expression": ast.unparse(prefix_node)
                            if prefix_node is not None
                            and static_string(module_id, prefix_node) is None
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
                            "prefix": static_string(module_id, prefix_node),
                            "prefix_expression": ast.unparse(prefix_node)
                            if prefix_node is not None
                            and static_string(module_id, prefix_node) is None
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

    framework_methods = {
        "fastapi": {
            "get",
            "post",
            "put",
            "delete",
            "options",
            "head",
            "patch",
            "trace",
        },
        "flask": {"get", "post", "put", "delete", "patch"},
    }
    http_methods = framework_methods["fastapi"] | framework_methods["flask"]

    def method_values(
        call: ast.Call, decorator_method: str, framework: str
    ) -> tuple[list[str], str | None]:
        if decorator_method in http_methods:
            return [decorator_method.upper()], None
        methods_node = _keyword(call, "methods")
        if methods_node is None or (
            isinstance(methods_node, ast.Constant) and methods_node.value is None
        ):
            return ["GET"], None
        if isinstance(methods_node, (ast.List, ast.Tuple, ast.Set)):
            values = [_string_value(value) for value in methods_node.elts]
            if all(value is not None for value in values):
                result = sorted({value.upper() for value in values if value})
                return result or ["GET"], None
        return [], ast.unparse(methods_node)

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
                        supported_methods = framework_methods[container["framework"]]
                        if decorator_method not in supported_methods | {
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
                        literal_path = static_string(module_id, path_node)
                        path_expression = (
                            ast.unparse(path_node)
                            if path_node is not None and literal_path is None
                            else None
                        )
                        methods, methods_expression = (
                            method_values(
                                call, decorator_method, container["framework"]
                            )
                            if call
                            else ([decorator_method.upper()], None)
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
                                    "methods_dynamic": methods_expression is not None,
                                    "methods_expression": methods_expression,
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
