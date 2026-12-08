from __future__ import annotations

import ast
import tokenize
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_METHODS = {"get", "post", "put", "delete", "patch", "options", "head", "trace"}
_SKIP = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "node_modules",
    "build",
    "dist",
    "target",
}


@dataclass
class _Module:
    name: str
    path: str
    tree: ast.Module
    package: bool
    fastapi: bool
    names: dict[str, Any] = field(default_factory=dict)
    state: str = "new"


@dataclass
class _Container:
    name: str
    kind: str
    prefix: str | None
    prefix_expression: str
    tags: list[str]
    tag_expression: str
    routes: list[dict[str, Any]] = field(default_factory=list)


def _keyword(call: ast.Call, name: str) -> ast.AST | None:
    return next((kw.value for kw in call.keywords if kw.arg == name), None)


def _expression(node: ast.AST | None) -> str:
    return ast.unparse(node) if node is not None else ""


def _literal(node: ast.AST | None, default: str = "") -> str | None:
    if node is None:
        return default
    return (
        node.value
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        else None
    )


def _tags(node: ast.AST | None) -> tuple[list[str], str]:
    if node is None:
        return [], ""
    if isinstance(node, (ast.List, ast.Tuple)):
        values = [_literal(item, "") for item in node.elts]
        visible = [value for value in values if value is not None]
        return visible, _expression(node) if None in values else ""
    return [], _expression(node)


def scan_routes(project: Path) -> dict[str, Any]:
    """静态扫描模块顶层的 FastAPI 声明，未知表达式仅进入待确认清单。"""
    project = Path(project).expanduser().resolve()
    if not project.is_dir():
        raise ValueError(f"项目目录不存在：{project}")
    modules: dict[str, _Module] = {}
    sources: dict[str, str] = {}
    pending: list[dict[str, Any]] = []
    containers: list[_Container] = []
    declarations: list[dict[str, Any]] = []

    def issue(
        module: _Module | str,
        node: ast.AST,
        reason: str,
        expression: str = "",
        **context: Any,
    ) -> None:
        pending.append(
            {
                "reason": reason,
                "expression": expression or _expression(node),
                "source_path": module.path if isinstance(module, _Module) else module,
                "lineno": getattr(node, "lineno", 1),
                "handler_name": "",
                "methods": [],
                "tags": [],
                "group": "",
                "path": None,
                "resolved": False,
                **context,
            }
        )

    root_package = (project / "__init__.py").is_file()
    for path in sorted(project.rglob("*.py")):
        relative = path.relative_to(project)
        if any(part in _SKIP or part.startswith(".") for part in relative.parts):
            continue
        source_path = relative.as_posix()
        try:
            with tokenize.open(path) as stream:
                source = stream.read()
            sources[source_path] = source
            tree = ast.parse(source, filename=source_path)
        except (OSError, UnicodeError, SyntaxError) as error:
            issue(source_path, ast.Pass(), f"文件无法静态解析：{error}")
            continue
        parts = list(relative.with_suffix("").parts)
        if parts[0] == "src":
            parts.pop(0)
        package = parts[-1] == "__init__"
        if package:
            parts.pop()
        if root_package:
            parts.insert(0, project.name)
        name = ".".join(parts) or project.name
        fastapi = any(
            isinstance(node, ast.ImportFrom)
            and (node.module or "").split(".")[0] == "fastapi"
            or isinstance(node, ast.Import)
            and any(alias.name.split(".")[0] == "fastapi" for alias in node.names)
            for node in ast.walk(tree)
        )
        modules[name] = _Module(name, source_path, tree, package, fastapi)

    def imported_name(module: _Module, node: ast.ImportFrom) -> str:
        if not node.level:
            return node.module or ""
        package = module.name if module.package else module.name.rpartition(".")[0]
        parts = package.split(".") if package else []
        parts = parts[: max(0, len(parts) - node.level + 1)]
        if node.module:
            parts.extend(node.module.split("."))
        return ".".join(parts)

    def module_binding(name: str) -> tuple[str, str]:
        if name in modules:
            process(modules[name])
        return ("module", name)

    def attribute(binding: Any, name: str) -> Any:
        if isinstance(binding, tuple) and binding[0] == "module":
            module_name = binding[1]
            if module_name in {"fastapi", "fastapi.routing", "fastapi.applications"}:
                if name in {"FastAPI", "APIRouter"}:
                    return ("constructor", name)
                if name in {"routing", "applications"}:
                    return ("module", f"{module_name}.{name}")
            if module_name in modules:
                process(modules[module_name])
                if name in modules[module_name].names:
                    return modules[module_name].names[name]
            child = f"{module_name}.{name}"
            if child in modules:
                return module_binding(child)
        return None

    def resolve(module: _Module, node: ast.AST) -> Any:
        if isinstance(node, ast.Name):
            return module.names.get(node.id)
        if isinstance(node, ast.Attribute):
            return attribute(resolve(module, node.value), node.attr)
        return None

    def route_context(route: dict[str, Any]) -> dict[str, Any]:
        return {
            key: route[key]
            for key in ("handler_name", "methods", "tags", "group", "lineno")
        }

    def relevant(module: _Module, receiver: ast.AST) -> bool:
        value = resolve(module, receiver)
        return isinstance(value, _Container) or (
            module.fastapi
            and ((isinstance(value, tuple) and value[0] == "unknown") or value is None)
        )

    def unsupported_scope(module: _Module, node: ast.AST) -> None:
        for child in ast.walk(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for decorator in child.decorator_list:
                    if (
                        isinstance(decorator, ast.Call)
                        and isinstance(decorator.func, ast.Attribute)
                        and decorator.func.attr in _METHODS | {"api_route"}
                        and relevant(module, decorator.func.value)
                    ):
                        issue(
                            module,
                            child,
                            "路由位于函数、类或条件作用域中，需确认实际注册过程",
                            _expression(decorator),
                            handler_name=child.name,
                        )
            if (
                isinstance(child, ast.Call)
                and isinstance(child.func, ast.Attribute)
                and child.func.attr in {"include_router", "mount", "add_api_route"}
                and relevant(module, child.func.value)
            ):
                issue(module, child, "挂载位于函数、类或条件作用域中，需确认执行条件")

    def declare(module: _Module, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        for decorator in reversed(node.decorator_list):
            if not isinstance(decorator, ast.Call) or not isinstance(
                decorator.func, ast.Attribute
            ):
                continue
            method = decorator.func.attr
            if method not in _METHODS | {"api_route"}:
                continue
            owner = resolve(module, decorator.func.value)
            if not isinstance(owner, _Container):
                if relevant(module, decorator.func.value):
                    issue(
                        module,
                        node,
                        "装饰器使用的路由对象或赋值别名无法静态确认",
                        _expression(decorator),
                        handler_name=node.name,
                    )
                continue
            path_node = (
                decorator.args[0] if decorator.args else _keyword(decorator, "path")
            )
            path = _literal(path_node) if path_node is not None else None
            reasons = []
            if path is None:
                reasons.append("接口路径不是字面量字符串")
            if owner.prefix is None:
                reasons.append("路由器前缀无法静态解析")
            methods_node = _keyword(decorator, "methods")
            if method in _METHODS:
                methods = [method.upper()]
            elif methods_node is None:
                methods = ["GET"]
            elif isinstance(methods_node, (ast.List, ast.Tuple, ast.Set)) and all(
                _literal(item) is not None for item in methods_node.elts
            ):
                methods = sorted({_literal(item).upper() for item in methods_node.elts})
            else:
                methods = []
                reasons.append("HTTP 方法不是字面量列表")
            if any(kw.arg is None for kw in decorator.keywords):
                reasons.append("装饰器包含动态关键字参数")
            tags, tag_expression = _tags(_keyword(decorator, "tags"))
            route = {
                "declaration": f"{module.path}:{decorator.lineno}",
                "methods": methods,
                "path": owner.prefix + path
                if owner.prefix is not None and path is not None
                else None,
                "tags": [*owner.tags, *tags],
                "tag_expressions": [
                    value for value in (owner.tag_expression, tag_expression) if value
                ],
                "group": owner.name,
                "handler_name": node.name,
                "source_path": module.path,
                "lineno": node.lineno,
                "expression": " + ".join(
                    part
                    for part in (
                        repr(owner.prefix)
                        if owner.prefix is not None
                        else owner.prefix_expression,
                        _expression(path_node),
                    )
                    if part
                ),
                "reasons": reasons,
            }
            owner.routes.append(route)
            declarations.append(route)
        for child in node.body:
            unsupported_scope(module, child)

    def mount(module: _Module, call: ast.Call) -> None:
        parent = resolve(module, call.func.value)
        if not isinstance(parent, _Container):
            if relevant(module, call.func.value):
                issue(module, call, "挂载目标或赋值别名无法静态确认")
            return
        if call.func.attr != "include_router":
            issue(module, call, "此挂载写法需人工确认；首版仅解析 include_router")
            return
        child_node = call.args[0] if call.args else _keyword(call, "router")
        child = resolve(module, child_node) if child_node is not None else None
        if not isinstance(child, _Container) or child.kind != "APIRouter":
            issue(module, call, "include_router 的路由器、工厂调用或别名无法静态确认")
            return
        if child is parent:
            issue(module, call, "路由器包含自身，需人工检查注册过程")
            return
        prefix_node = _keyword(call, "prefix")
        prefix = _literal(prefix_node)
        tags, tag_expression = _tags(_keyword(call, "tags"))
        dynamic_kwargs = any(kw.arg is None for kw in call.keywords)
        for route in tuple(child.routes):
            reasons = list(route["reasons"])
            if prefix is None or parent.prefix is None or dynamic_kwargs:
                reasons.append("include_router 的前缀或关键字参数无法静态解析")
            path = (
                parent.prefix + prefix + route["path"]
                if prefix is not None
                and parent.prefix is not None
                and route["path"] is not None
                and not dynamic_kwargs
                else None
            )
            parent.routes.append(
                {
                    **route,
                    "path": path,
                    "tags": [*parent.tags, *tags, *route["tags"]],
                    "tag_expressions": [
                        value
                        for value in (
                            parent.tag_expression,
                            tag_expression,
                            *route["tag_expressions"],
                        )
                        if value
                    ],
                    "expression": " + ".join(
                        part
                        for part in (
                            repr(parent.prefix)
                            if parent.prefix is not None
                            else parent.prefix_expression,
                            _expression(prefix_node),
                            route["expression"],
                        )
                        if part
                    ),
                    "reasons": reasons,
                }
            )
        if not child.routes and (prefix is None or dynamic_kwargs):
            issue(module, call, "include_router 的前缀或关键字参数无法静态解析")

    def process(module: _Module) -> None:
        if module.state != "new":
            return
        module.state = "processing"
        for node in module.tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    module_binding(alias.name)
                    local = alias.asname or alias.name.split(".")[0]
                    target = alias.name if alias.asname else alias.name.split(".")[0]
                    module.names[local] = module_binding(target)
            elif isinstance(node, ast.ImportFrom):
                binding = module_binding(imported_name(module, node))
                for alias in node.names:
                    module.names[alias.asname or alias.name] = attribute(
                        binding, alias.name
                    )
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = (
                    node.targets if isinstance(node, ast.Assign) else [node.target]
                )
                value = node.value
                constructor = (
                    resolve(module, value.func) if isinstance(value, ast.Call) else None
                )
                for target in targets:
                    if not isinstance(target, ast.Name):
                        continue
                    if (
                        isinstance(constructor, tuple)
                        and constructor[0] == "constructor"
                    ):
                        prefix_node = _keyword(value, "prefix")
                        prefix = _literal(prefix_node)
                        dynamic_kwargs = any(kw.arg is None for kw in value.keywords)
                        tags, tag_expression = _tags(_keyword(value, "tags"))
                        container = _Container(
                            f"{module.name}:{target.id}",
                            constructor[1],
                            None if dynamic_kwargs else prefix,
                            _expression(prefix_node) or _expression(value),
                            tags,
                            tag_expression,
                        )
                        module.names[target.id] = container
                        containers.append(container)
                    else:
                        previous = resolve(module, value) if value is not None else None
                        module.names[target.id] = (
                            ("unknown", _expression(value))
                            if isinstance(previous, _Container)
                            or isinstance(value, ast.Call)
                            else None
                        )
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                declare(module, node)
            elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                call = node.value
                if isinstance(call.func, ast.Attribute) and call.func.attr in {
                    "include_router",
                    "mount",
                    "add_api_route",
                }:
                    mount(module, call)
            else:
                unsupported_scope(module, node)
        module.state = "done"

    for module in modules.values():
        process(module)

    routes = []
    mounted: set[str] = set()
    for container in containers:
        if container.kind != "FastAPI":
            continue
        for route in container.routes:
            mounted.add(route["declaration"])
            context = route_context(route)
            if route["reasons"] or route["path"] is None:
                issue(
                    route["source_path"],
                    ast.Pass(),
                    "；".join(dict.fromkeys(route["reasons"])) or "完整路径无法确认",
                    route["expression"],
                    **context,
                )
                continue
            if not route["path"].startswith("/"):
                issue(
                    route["source_path"],
                    ast.Pass(),
                    "接口完整路径未以 / 开头，需检查声明",
                    route["expression"],
                    **context,
                )
                continue
            routes.append(
                {
                    **{
                        key: value
                        for key, value in route.items()
                        if key not in {"reasons", "declaration", "tag_expressions"}
                    },
                    "tags": list(dict.fromkeys(route["tags"])),
                    "app": container.name,
                    "resolved": True,
                }
            )
            if route["tag_expressions"]:
                issue(
                    route["source_path"],
                    ast.Pass(),
                    "标签包含动态表达式，仅展示已确认的字面量标签",
                    "; ".join(dict.fromkeys(route["tag_expressions"])),
                    **context,
                )
    for route in declarations:
        if route["declaration"] not in mounted:
            issue(
                route["source_path"],
                ast.Pass(),
                "路由器未发现可确认的 FastAPI 挂载，需确认入口及完整前缀",
                route["expression"],
                **route_context(route),
            )
    routes.sort(
        key=lambda route: (
            route["path"],
            route["methods"],
            route["source_path"],
            route["lineno"],
        )
    )
    unique_pending = {
        (item["source_path"], item["lineno"], item["reason"], item["expression"]): item
        for item in pending
    }
    source_paths = {item["source_path"] for item in routes} | {
        item["source_path"] for item in unique_pending.values()
    }
    return {
        "routes": routes,
        "pending": sorted(
            unique_pending.values(),
            key=lambda item: (item["source_path"], item["lineno"], item["reason"]),
        ),
        "sources": {
            path: sources[path] for path in sorted(source_paths) if path in sources
        },
    }
