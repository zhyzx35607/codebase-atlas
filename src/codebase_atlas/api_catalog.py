from __future__ import annotations

import ast
import html
import json
import os
import re
import shlex
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from .indexer import index_project

_PATH_PARAMETER = re.compile(r"\{([A-Za-z_]\w*)(?::[^}]+)?\}")
_MARKERS = {"Body", "Query", "Path", "Header", "Cookie", "Depends"}
_SENSITIVE_NAME_COMPONENTS = {
    "auth",
    "authorization",
    "bearer",
    "cookie",
    "credential",
    "credentials",
    "password",
    "passwd",
    "passphrase",
    "private",
    "pwd",
    "secret",
    "session",
    "token",
    "jwt",
}


def _name(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _name(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


def _annotation_name(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Subscript):
        if _name(node.value) == "Annotated":
            inner = (
                node.slice.elts[0] if isinstance(node.slice, ast.Tuple) else node.slice
            )
            return _annotation_name(inner)
        return _annotation_name(node.value)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return None
    return _name(node)


def _literal(node: ast.AST | None) -> Any:
    if node is None:
        return None
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError):
        return None


def _type_name(node: ast.AST | None) -> str:
    if node is None:
        return "未知"
    if isinstance(node, ast.Subscript) and _name(node.value) == "Annotated":
        node = node.slice.elts[0] if isinstance(node.slice, ast.Tuple) else node.slice
    return ast.unparse(node)


def _default_example(type_name: str, default: ast.AST | None) -> tuple[Any, bool]:
    if default is not None:
        value = _literal(default)
        if value is not None:
            return value, True
        if isinstance(default, ast.Constant) and default.value is None:
            return _example_for_type(type_name)
        return "待补充", False
    return _example_for_type(type_name)


def _example_for_type(type_name: str) -> tuple[Any, bool]:
    normalized = type_name.replace("typing.", "").replace("builtins.", "")
    if normalized.startswith("Optional[") and normalized.endswith("]"):
        normalized = normalized[9:-1]
    candidates = [part.strip().rsplit(".", 1)[-1] for part in normalized.split("|")]
    for name in candidates:
        if name == "bool":
            return True, True
        if name == "float":
            return 1.0, True
        if name in {"int", "Integer"}:
            return 1, True
        if name in {"str", "String"}:
            return "请填写", True
    return "待补充", False


def _is_sensitive_name(name: str) -> bool:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    components = set(re.findall(r"[a-z0-9]+", spaced.lower()))
    if components & _SENSITIVE_NAME_COMPONENTS or "apikey" in components:
        return True
    return "key" in components and (
        len(components) == 1
        or bool(
            components
            & {"access", "api", "client", "encryption", "private", "service", "signing"}
        )
    )


def _field_example(
    name: str, python_name: str, type_name: str, default: ast.AST | None
) -> tuple[Any, bool]:
    if _is_sensitive_name(name) or _is_sensitive_name(python_name):
        return "请填写", False
    return _default_example(type_name, default)


def _redact_url_credentials(url: str) -> str:
    parts = urlsplit(url)
    netloc = parts.netloc
    if parts.username is not None or parts.password is not None:
        host = netloc.rsplit("@", 1)[-1]
        netloc = f"REDACTED:REDACTED@{host}"
    query = urlencode(
        [
            (name, "REDACTED" if _is_sensitive_name(name) else value)
            for name, value in parse_qsl(parts.query, keep_blank_values=True)
        ]
    )
    return urlunsplit(parts._replace(netloc=netloc, query=query)).rstrip("/")


def _call_markers(node: ast.AST | None) -> set[str]:
    found: set[str] = set()
    if node is None:
        return found
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            marker = (_name(child.func) or "").split(".")[-1]
            if marker in _MARKERS:
                found.add(marker)
    return found


def _parameter_default(default: ast.AST | None) -> tuple[ast.AST | None, bool]:
    """Unwrap FastAPI marker defaults and report whether the field is required."""
    if not isinstance(default, ast.Call):
        return default, default is None
    marker = (_name(default.func) or "").split(".")[-1]
    if marker not in {"Body", "Query", "Path"}:
        return default, False
    marker_default = (
        default.args[0]
        if default.args
        else next(
            (item.value for item in default.keywords if item.arg == "default"), None
        )
    )
    if marker_default is None or (
        isinstance(marker_default, ast.Constant) and marker_default.value is Ellipsis
    ):
        return None, True
    return marker_default, False


def _marker_alias(*nodes: ast.AST | None) -> str | None:
    for node in nodes:
        if node is None:
            continue
        for child in ast.walk(node):
            if not isinstance(child, ast.Call):
                continue
            marker = (_name(child.func) or "").split(".")[-1]
            if marker not in {"Body", "Query", "Path"}:
                continue
            alias = next(
                (item.value for item in child.keywords if item.arg == "alias"), None
            )
            value = _literal(alias)
            if isinstance(value, str):
                return value
    return None


def _model_fields(
    module_tree: ast.Module, module: dict[str, Any]
) -> dict[str, list[dict[str, Any]]]:
    imported_bases = {"BaseModel"}
    for item in module.get("imports", []):
        if item.get("module") == "pydantic" and item.get("name") == "BaseModel":
            imported_bases.add(item.get("alias") or "BaseModel")

    models: dict[str, list[dict[str, Any]]] = {}
    for node in module_tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        bases = {_name(base) for base in node.bases}
        if not any(base and base.split(".")[-1] in imported_bases for base in bases):
            continue
        fields: list[dict[str, Any]] = []
        for statement in node.body:
            if not isinstance(statement, ast.AnnAssign) or not isinstance(
                statement.target, ast.Name
            ):
                continue
            type_name = _type_name(statement.annotation)
            if "ClassVar" in type_name:
                continue
            default = statement.value
            has_default = default is not None
            alias = None
            if isinstance(default, ast.Call) and (_name(default.func) or "").endswith(
                "Field"
            ):
                alias = _literal(
                    next(
                        (kw.value for kw in default.keywords if kw.arg == "alias"), None
                    )
                )
                default = next(
                    (
                        arg
                        for arg in default.args
                        if not isinstance(arg, ast.Constant)
                        or arg.value is not Ellipsis
                    ),
                    next(
                        (kw.value for kw in default.keywords if kw.arg == "default"),
                        None,
                    ),
                )
                has_default = default is not None
            field_name = alias if isinstance(alias, str) else statement.target.id
            example, known = _field_example(
                field_name, statement.target.id, type_name, default
            )
            fields.append(
                {
                    "name": field_name,
                    "python_name": statement.target.id,
                    "type": type_name,
                    "required": not has_default,
                    "include_in_example": not (
                        isinstance(default, ast.Constant) and default.value is None
                    ),
                    "example": example,
                    "known": known,
                }
            )
        models[node.name] = fields
    return models


def _function_parameters(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    route_path: str | None,
    models: dict[str, list[dict[str, Any]]],
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    bool,
]:
    args = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
    defaults: dict[str, ast.AST | None] = {}
    positional = [*node.args.posonlyargs, *node.args.args]
    if node.args.defaults:
        for argument, default in zip(
            positional[-len(node.args.defaults) :], node.args.defaults
        ):
            defaults[argument.arg] = default
    for argument, default in zip(node.args.kwonlyargs, node.args.kw_defaults):
        defaults[argument.arg] = default

    path_names = set(_PATH_PARAMETER.findall(route_path or ""))
    path_fields: list[dict[str, Any]] = []
    query_fields: list[dict[str, Any]] = []
    body_fields: list[dict[str, Any]] = []
    uncertain = False
    for argument in args:
        if argument.arg in {"self", "cls"}:
            continue
        annotation = argument.annotation
        type_name = _type_name(annotation)
        default = defaults.get(argument.arg)
        markers = _call_markers(annotation) | _call_markers(default)
        if markers & {"Depends", "Header", "Cookie"}:
            continue
        example_default, required = _parameter_default(default)
        alias = _marker_alias(default, annotation)
        field_name = alias or argument.arg
        example, known = _field_example(
            field_name, argument.arg, type_name, example_default
        )
        field = {
            "name": field_name,
            "python_name": argument.arg,
            "type": type_name,
            "required": required,
            "include_in_example": not (
                isinstance(example_default, ast.Constant)
                and example_default.value is None
            ),
            "example": example,
            "known": known,
        }
        if argument.arg in path_names or "Path" in markers:
            path_fields.append(field)
            if type_name == "未知":
                uncertain = True
        elif "Body" in markers:
            model_name = _annotation_name(annotation)
            fields = models.get(model_name or "")
            if fields:
                body_fields.extend(fields)
            else:
                field["body_parameter"] = True
                field["embedded"] = any(
                    child.arg == "embed" and _literal(child.value) is True
                    for source in (default, annotation)
                    if source is not None
                    for child in ast.walk(source)
                    if isinstance(child, ast.keyword)
                )
                body_fields.append(field)
                if type_name == "未知":
                    uncertain = True
        elif "Query" in markers:
            model_name = _annotation_name(annotation)
            fields = models.get(model_name or "")
            if fields:
                query_fields.extend(fields)
            else:
                query_fields.append(field)
                if type_name == "未知":
                    uncertain = True
        else:
            model_name = _annotation_name(annotation)
            fields = models.get(model_name or "")
            if fields:
                body_fields.extend(fields)
            elif not (markers & {"Body", "Path"}):
                query_fields.append(field)
                if type_name == "未知":
                    uncertain = True
    if node.args.vararg or node.args.kwarg:
        uncertain = True
    return path_fields, query_fields, body_fields, uncertain


def _route_details(root: Path, data: dict[str, Any]) -> list[dict[str, Any]]:
    trees: dict[str, tuple[ast.Module, dict[str, list[dict[str, Any]]]]] = {}
    functions: dict[tuple[str, int], ast.FunctionDef | ast.AsyncFunctionDef] = {}
    modules = {module["id"]: module for module in data["modules"]}
    for module_id, module in modules.items():
        source_path = root / module["path"]
        try:
            tree = ast.parse(
                source_path.read_text(encoding="utf-8"), filename=str(source_path)
            )
        except (OSError, SyntaxError, UnicodeError):
            continue
        trees[module_id] = (tree, _model_fields(tree, module))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions[(module_id, node.lineno)] = node

    for module_id, module in modules.items():
        tree_info = trees.get(module_id)
        if not tree_info:
            continue
        local_models = tree_info[1]
        for imported in module.get("imports", []):
            target_module = imported.get("target")
            imported_name = imported.get("name")
            if (
                imported.get("statement") == "from"
                and target_module in trees
                and imported_name in trees[target_module][1]
            ):
                local_models[imported.get("alias") or imported_name] = trees[
                    target_module
                ][1][imported_name]

    records: list[dict[str, Any]] = []
    for route in data["routes"]:
        module_id = route["module"]
        tree_info = trees.get(module_id)
        function = functions.get((module_id, route["lineno"]))
        path = route["path"] if route["resolved"] else None
        path_fields: list[dict[str, Any]] = []
        query_fields: list[dict[str, Any]] = []
        body_fields: list[dict[str, Any]] = []
        uncertain = not route["resolved"] or tree_info is None or function is None
        if tree_info and function:
            path_fields, query_fields, body_fields, parameter_uncertain = (
                _function_parameters(
                    function, path or route["path_expression"], tree_info[1]
                )
            )
            uncertain |= parameter_uncertain
        path_fields.sort(key=lambda item: item["name"])
        included_body_fields = [
            field for field in body_fields if field.get("include_in_example", True)
        ]
        scalar_body = (
            body_fields[0]
            if len(body_fields) == 1 and body_fields[0].get("body_parameter")
            else None
        )
        body = (
            scalar_body["example"]
            if scalar_body and not scalar_body.get("embedded", False)
            else {field["name"]: field["example"] for field in included_body_fields}
        )
        base_parts = urlsplit(data["base_url"])
        base_url = urlunsplit(base_parts._replace(query="", fragment="")).rstrip("/")
        example_path = path or "/待补充路径"
        for field in path_fields:
            value = field["example"] if field["known"] else "待补充"
            example_path = re.sub(
                rf"\{{{re.escape(field.get('python_name', field['name']))}(?::[^}}]+)?\}}",
                quote(str(value), safe=""),
                example_path,
            )
        if path:
            example_path = _PATH_PARAMETER.sub("待补充", example_path)
        query = parse_qsl(base_parts.query, keep_blank_values=True) + [
            (field["name"], str(field["example"]))
            for field in query_fields
            if field.get("include_in_example", True)
        ]
        url = base_url + "/" + example_path.lstrip("/")
        if query:
            url += "?" + urlencode(query)
        method = route["methods"][0] if route["methods"] else "GET"
        command = f"curl -X {method} {shlex.quote(url)}"
        if body_fields:
            body_text = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
            command += " -H 'Content-Type: application/json' --data " + shlex.quote(
                body_text
            )
        if not route["resolved"]:
            uncertain = True
        records.append(
            {
                **route,
                "path_display": route["path"]
                if route["resolved"]
                else f"待补充（{route['path_expression'] or '动态路径'}）",
                "path_fields": path_fields,
                "query_fields": query_fields,
                "body_fields": body_fields,
                "body_example": body,
                "curl": command,
                "uncertain": uncertain
                or any(
                    not field["known"]
                    for field in path_fields + query_fields + body_fields
                ),
            }
        )
    return records


def build_api_catalog(root: str | Path, base_url: str) -> dict[str, Any]:
    project = Path(root).expanduser().resolve()
    if not project.is_dir():
        raise ValueError(f"FastAPI 项目目录不存在：{project}")
    index = index_project(project)
    safe_base_url = _redact_url_credentials(base_url)
    index["base_url"] = safe_base_url
    routes = [
        route
        for route in _route_details(project, index)
        if route["framework"] == "fastapi"
    ]
    return {
        "root": index["root"],
        "project_path": str(project),
        "base_url": safe_base_url,
        "routes": routes,
    }


def _field_list(fields: list[dict[str, Any]]) -> str:
    if not fields:
        return "无"
    return "；".join(
        f"{field['name']}: {field['type']}（{'必填' if field['required'] else '可选'}，示例 {field['example']!r}）"
        + (" [待补充]" if not field["known"] else "")
        for field in fields
    )


def render_terminal(data: dict[str, Any]) -> str:
    routes = data["routes"]
    if not routes:
        return "未发现可静态识别的 FastAPI 路由。\n"
    grouped: dict[str, list[dict[str, Any]]] = {}
    for route in routes:
        group = route["prefixes"][0] if route["prefixes"] else "默认路由"
        grouped.setdefault(group, []).append(route)
    lines = [f"接口目录：{data['root']}（{len(routes)} 个路由）"]
    for group, items in grouped.items():
        lines.append(f"\n[{group}]")
        for route in items:
            methods = ", ".join(route["methods"])
            pending = "  [含待补充项]" if route["uncertain"] else ""
            lines.append(f"{methods:<12} {route['path_display']}{pending}")
            lines.append(f"  查询参数：{_field_list(route['query_fields'])}")
            lines.append(f"  路径参数：{_field_list(route['path_fields'])}")
            lines.append(f"  请求体字段：{_field_list(route['body_fields'])}")
            lines.append(f"  源码：{route['source_path']}:{route['lineno']}")
            lines.append(f"  curl：{route['curl']}")
    lines.append(
        "\n字段来自静态语法分析；动态表达式及无法确定的字段标记为待补充，不代表完整 OpenAPI。"
    )
    return "\n".join(lines) + "\n"


def render_html(data: dict[str, Any], report_path: Path) -> str:
    report_dir = report_path.resolve().parent
    groups: dict[str, list[dict[str, Any]]] = {}
    for route in data["routes"]:
        group = route["prefixes"][0] if route["prefixes"] else "默认路由"
        groups.setdefault(group, []).append(route)

    def e(value: Any) -> str:
        return html.escape(str(value), quote=True)

    def fields(items: list[dict[str, Any]]) -> str:
        if not items:
            return "<p>无</p>"
        rows = "".join(
            "<tr><td>"
            + e(item["name"])
            + "</td><td>"
            + e(item["type"])
            + "</td><td>"
            + e(item["example"])
            + "</td><td>"
            + ("是" if item["required"] else "否")
            + "</td><td>"
            + ("是" if not item["known"] else "否")
            + "</td></tr>"
            for item in items
        )
        return (
            "<table><thead><tr><th>名称</th><th>类型</th><th>示例</th><th>必填</th><th>待补充</th></tr></thead><tbody>"
            + rows
            + "</tbody></table>"
        )

    parts = [
        "<!doctype html><html lang='zh-CN'><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        "<title>接口目录</title><style>body{font:16px system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#172033}article{border:1px solid #ccd4e0;border-radius:8px;padding:1rem;margin:1rem 0}h1,h2{color:#173b67}table{border-collapse:collapse;width:100%}th,td{text-align:left;border-bottom:1px solid #ddd;padding:.45rem}textarea{box-sizing:border-box;width:100%;min-height:4.5rem;font:14px ui-monospace,monospace;padding:.7rem}.note{color:#654b00;background:#fff4cf;padding:.7rem}</style><body>",
        f"<h1>{e(data['root'])} 接口目录</h1><p>服务地址：{e(data['base_url'])}；共 {len(data['routes'])} 个静态路由记录。</p>",
        "<p class='note'>字段来自静态语法分析，不是完整 OpenAPI。动态路径和无法确定的字段请按源码补充。</p>",
    ]
    if not data["routes"]:
        parts.append("<p>未发现可静态识别的 FastAPI 路由。</p>")
    for group, routes in groups.items():
        parts.append(f"<h2>路由分组：{e(group)}</h2>")
        for route in routes:
            source = Path(data["project_path"]) / route["source_path"]
            href = Path(os.path.relpath(source.resolve(), report_dir)).as_posix()
            href += f"#L{route['lineno']}"
            state = " <strong>含待补充项</strong>" if route["uncertain"] else ""
            parts.append(
                f"<article><h3>{e(', '.join(route['methods']))} {e(route['path_display'])}{state}</h3>"
                f"<p>路径参数</p>{fields(route['path_fields'])}"
                f"<p>查询参数</p>{fields(route['query_fields'])}"
                f"<p>请求体字段</p>{fields(route['body_fields'])}"
                f"<p>源码：<a href='{e(quote(href, safe='/:#'))}'>{e(route['source_path'])}:{route['lineno']}</a></p>"
                f"<label>可编辑 curl 示例<textarea spellcheck='false'>{e(route['curl'])}</textarea></label></article>"
            )
    parts.append(
        "<footer>路径和参数通过 Python AST 静态识别；未能解析的内容会标为待补充。</footer></body></html>"
    )
    return "\n".join(parts) + "\n"
