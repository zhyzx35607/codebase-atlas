"""为指定模块生成简体中文接口速查页。"""

from __future__ import annotations

import ast
import hashlib
import html
import re
import textwrap
import tokenize
from pathlib import Path
from typing import Any

from codebase_atlas.indexer import index_project


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def _source_id(path: str, line: int) -> str:
    digest = hashlib.sha256(path.encode("utf-8")).hexdigest()[:12]
    return f"source-{digest}-{line}"


def _safe_source(root: Path, relative: str) -> tuple[Path, str]:
    path = (root / relative).resolve()
    try:
        path.relative_to(root)
    except ValueError as error:
        raise ValueError(f"索引中的源码路径超出项目目录：{relative}") from error
    if not path.is_file():
        raise ValueError(f"源码文件不存在：{relative}")
    try:
        contents = path.read_bytes()
        if path.suffix == ".py":
            encoding, _ = tokenize.detect_encoding(
                iter(contents.splitlines(keepends=True)).__next__
            )
            source = contents.decode(encoding)
        else:
            source = contents.decode("utf-8")
    except (OSError, UnicodeError, SyntaxError, StopIteration) as error:
        raise ValueError(f"无法读取源码文件：{relative}") from error
    return path, source


def _is_rust_public(symbol: dict[str, Any]) -> bool:
    declaration = str(symbol.get("source", "")).lstrip()
    return bool(re.match(r"pub(?:\s|$)", declaration))


def _public_symbols(
    module: dict[str, Any], index: dict[str, Any]
) -> list[dict[str, Any]]:
    symbols = module.get("symbols", [])
    language = module.get("language", "python")
    exports = module.get("exports")
    export_names = set(exports) if isinstance(exports, list) else None
    public: list[dict[str, Any]] = []

    for symbol in symbols:
        if symbol.get("qualname", "").count("."):
            continue
        if symbol.get("kind") not in {"class", "function"}:
            continue
        name = str(symbol.get("name", ""))
        visible = (
            name in export_names
            if export_names is not None
            else not name.startswith("_")
        )
        if language == "rust":
            visible = _is_rust_public(symbol)
        if visible:
            public.append(symbol)

    # Python packages commonly expose symbols imported from another project module.
    # The index keeps the declaration at its original path, which gives the page a
    # useful source link even when the requested module is an __init__.py facade.
    if language != "rust":
        by_location = {
            (item.get("module"), item.get("qualname")): item
            for item in index.get("symbols", [])
            if item.get("kind") in {"class", "function"}
        }
        local_names = {str(item.get("name", "")) for item in public}
        for imported in module.get("imports", []):
            if imported.get("scope") is not None or not imported.get("name"):
                continue
            visible_name = str(imported.get("alias") or imported["name"])
            allowed = (
                visible_name in export_names
                if export_names is not None
                else not visible_name.startswith("_")
            )
            if not allowed or visible_name in local_names:
                continue
            origin = by_location.get((imported.get("module"), imported["name"]))
            if origin is None:
                continue
            alias = dict(origin)
            alias["name"] = visible_name
            alias["display_name"] = visible_name
            alias["reexported_from"] = module["name"]
            public.append(alias)
            local_names.add(visible_name)

    return sorted(
        public, key=lambda item: (int(item.get("lineno", 1)), item.get("name", ""))
    )


def _python_function(
    symbol: dict[str, Any],
) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    try:
        tree = ast.parse(textwrap.dedent(str(symbol.get("source", ""))))
    except SyntaxError:
        return None
    return next(
        (
            node
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        ),
        None,
    )


def _ast_text(node: ast.AST) -> str:
    return ast.unparse(node)


def _python_parameters(
    node: ast.FunctionDef | ast.AsyncFunctionDef, *, method: bool = False
) -> list[dict[str, str]]:
    positional = [*node.args.posonlyargs, *node.args.args]
    defaults: dict[str, ast.AST] = {}
    if node.args.defaults:
        defaults.update(
            zip(
                [item.arg for item in positional[-len(node.args.defaults) :]],
                node.args.defaults,
            )
        )
    defaults.update(
        (argument.arg, default)
        for argument, default in zip(node.args.kwonlyargs, node.args.kw_defaults)
        if default is not None
    )

    parameters = []
    arguments = [
        *node.args.posonlyargs,
        *node.args.args,
        *([node.args.vararg] if node.args.vararg else []),
        *node.args.kwonlyargs,
        *([node.args.kwarg] if node.args.kwarg else []),
    ]
    for argument in arguments:
        if method and argument.arg in {"self", "cls"}:
            continue
        annotation = _ast_text(argument.annotation) if argument.annotation else ""
        default = defaults.get(argument.arg)
        default_text = _ast_text(default) if default else ""
        parameters.append(
            {"name": argument.arg, "type": annotation, "default": default_text}
        )
    return parameters


def _python_signature(
    symbol: dict[str, Any], *, method: bool = False
) -> tuple[str, list[dict[str, str]], str]:
    node = _python_function(symbol)
    name = str(symbol.get("display_name") or symbol.get("name", "?"))
    if node is None:
        return f"{name}(…)", [], ""

    parameters = _python_parameters(node, method=method)
    original_parameters = _python_parameters(node)
    positional = [*node.args.posonlyargs, *node.args.args]
    default_map: dict[str, ast.AST] = {}
    if node.args.defaults:
        default_map.update(
            zip(
                [item.arg for item in positional[-len(node.args.defaults) :]],
                node.args.defaults,
            )
        )
    default_map.update(
        (argument.arg, default)
        for argument, default in zip(node.args.kwonlyargs, node.args.kw_defaults)
        if default is not None
    )

    rendered: list[str] = []
    positional_only_count = len(node.args.posonlyargs)
    ordinary = [*node.args.posonlyargs, *node.args.args]
    for index, argument in enumerate(ordinary):
        if method and argument.arg in {"self", "cls"}:
            continue
        item = next(
            value for value in original_parameters if value["name"] == argument.arg
        )
        rendered.append(_format_parameter(item))
        if positional_only_count and index + 1 == positional_only_count:
            rendered.append("/")
    if node.args.vararg:
        arg = node.args.vararg
        if not (method and arg.arg in {"self", "cls"}):
            item = next(
                value for value in original_parameters if value["name"] == arg.arg
            )
            rendered.append("*" + _format_parameter(item))
    elif node.args.kwonlyargs:
        rendered.append("*")
    for arg in node.args.kwonlyargs:
        item = next(value for value in original_parameters if value["name"] == arg.arg)
        rendered.append(_format_parameter(item))
    if node.args.kwarg:
        item = next(
            value
            for value in original_parameters
            if value["name"] == node.args.kwarg.arg
        )
        rendered.append("**" + _format_parameter(item))

    prefix = "async " if isinstance(node, ast.AsyncFunctionDef) else ""
    returns = _ast_text(node.returns) if node.returns else ""
    signature = f"{prefix}{name}({', '.join(rendered)})"
    if returns:
        signature += f" -> {returns}"
    return signature, parameters, ast.get_docstring(node) or ""


def _format_parameter(parameter: dict[str, str]) -> str:
    result = parameter["name"]
    if parameter["type"]:
        result += f": {parameter['type']}"
    if parameter["default"]:
        result += f" = {parameter['default']}"
    return result


def _rust_signature(symbol: dict[str, Any]) -> tuple[str, list[dict[str, str]], str]:
    source = str(symbol.get("source", ""))
    match = re.search(r"\bfn\s+([A-Za-z_]\w*)\s*(?:<[^>]*>)?\s*\(", source)
    if not match:
        return str(symbol.get("name", "?")), [], ""
    opening = source.find("(", match.start())
    depth = 0
    closing = opening
    for closing in range(opening, len(source)):
        if source[closing] == "(":
            depth += 1
        elif source[closing] == ")":
            depth -= 1
            if depth == 0:
                break
    signature = source[match.start() : closing + 1].strip()
    tail = source[closing + 1 :].split("{", 1)[0].split(";", 1)[0].strip()
    signature += f" {tail}" if tail else ""
    params_text = source[opening + 1 : closing]
    parameters = []
    for chunk in params_text.split(","):
        chunk = chunk.strip()
        if not chunk or chunk in {"&self", "&mut self", "self"}:
            continue
        name, _, type_name = chunk.partition(":")
        parameters.append(
            {"name": name.strip(), "type": type_name.strip(), "default": ""}
        )
    return signature, parameters, ""


def _function_details(
    symbol: dict[str, Any], language: str, *, method: bool = False
) -> tuple[str, list[dict[str, str]], str]:
    if language == "rust" or symbol.get("language") == "rust":
        return _rust_signature(symbol)
    return _python_signature(symbol, method=method)


def _parameter_list(parameters: list[dict[str, str]]) -> str:
    if not parameters:
        return '<p class="parameters"><strong>参数：</strong>无</p>'
    items = []
    for parameter in parameters:
        label = parameter["name"]
        if parameter["type"]:
            label += f"：{parameter['type']}"
        if parameter["default"]:
            label += f"（默认 {parameter['default']}）"
        items.append(f"<code>{_escape(label)}</code>")
    return f'<p class="parameters"><strong>参数：</strong>{"、".join(items)}</p>'


def _source_link(symbol: dict[str, Any]) -> str:
    path = str(symbol.get("path", ""))
    line = int(symbol.get("lineno", 1))
    target = _source_id(path, line)
    label = f"{path}:{line}"
    return f'<a class="source-link" href="#{target}">{_escape(label)} <span aria-hidden="true">↘</span></a>'


def _render_function(
    symbol: dict[str, Any], language: str, *, method: bool = False
) -> str:
    signature, parameters, doc = _function_details(symbol, language, method=method)
    description = f'<p class="description">{_escape(doc)}</p>' if doc else ""
    return (
        '<article class="function">'
        f"<h3><code>{_escape(signature)}</code></h3>"
        f"{_parameter_list(parameters)}{description}"
        f'<p class="location">源码：{_source_link(symbol)}</p>'
        "</article>"
    )


def _render_class(
    symbol: dict[str, Any], all_symbols: list[dict[str, Any]], language: str
) -> str:
    name = str(symbol.get("display_name") or symbol.get("name", "?"))
    bases = symbol.get("bases", [])
    declaration = f"class {name}"
    if bases:
        declaration += f"({', '.join(str(item) for item in bases)})"
    doc = ""
    if language != "rust":
        try:
            tree = ast.parse(textwrap.dedent(str(symbol.get("source", ""))))
            class_node = next(
                (item for item in tree.body if isinstance(item, ast.ClassDef)), None
            )
            if class_node:
                doc = ast.get_docstring(class_node) or ""
        except SyntaxError:
            pass
    methods = [
        item
        for item in all_symbols
        if item.get("kind") == "function"
        and item.get("module") == symbol.get("module")
        and item.get("qualname", "").startswith(f"{symbol.get('qualname', '')}.")
        and "."
        not in item.get("qualname", "")[len(str(symbol.get("qualname", ""))) + 1 :]
        and (
            item.get("name") == "__init__"
            or not str(item.get("name", "")).startswith("_")
        )
        and (language != "rust" or _is_rust_public(item))
    ]
    methods.sort(key=lambda item: (int(item.get("lineno", 1)), item.get("name", "")))
    members = "".join(_render_function(item, language, method=True) for item in methods)
    methods_html = (
        f'<div class="members"><h4>公开成员函数</h4>{members}</div>' if methods else ""
    )
    description = f'<p class="description">{_escape(doc)}</p>' if doc else ""
    return (
        '<article class="class-card">'
        f"<h2><code>{_escape(declaration)}</code></h2>"
        f'{description}<p class="location">源码：{_source_link(symbol)}</p>'
        f"{methods_html}</article>"
    )


def _render_sources(sources: dict[str, str]) -> str:
    sections = []
    for path, source in sorted(sources.items()):
        rows = []
        for number, line in enumerate(source.splitlines(), start=1):
            rows.append(
                f'<span class="code-line" id="{_source_id(path, number)}">'
                f'<span class="line-number">{number:>4}</span>'
                f"<code>{_escape(line)}</code></span>"
            )
        lines_html = "\n".join(rows)
        sections.append(
            f'<section class="source-file"><h3><code>{_escape(path)}</code></h3>'
            f"<pre>{lines_html}</pre></section>"
        )
    return "".join(sections)


def render_module_reference(
    module: dict[str, Any],
    symbols: list[dict[str, Any]],
    sources: dict[str, str],
    *,
    all_symbols: list[dict[str, Any]] | None = None,
) -> str:
    """Render the selected indexed module and its embedded source navigation."""
    language = str(module.get("language", "python"))
    functions = [item for item in symbols if item.get("kind") == "function"]
    classes = [item for item in symbols if item.get("kind") == "class"]
    member_symbols = (
        all_symbols if all_symbols is not None else module.get("symbols", [])
    )
    cards = "".join(_render_class(item, member_symbols, language) for item in classes)
    cards += "".join(_render_function(item, language) for item in functions)
    if not cards:
        cards = '<p class="empty">该模块没有发现公开类或函数。</p>'
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_escape(module["name"])} · 模块接口速查</title>
  <style>
    :root {{ color-scheme: light; --ink: #18312d; --muted: #60736e; --line: #dce6e2; --accent: #087e68; --paper: #fff; --canvas: #f2f6f4; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; color: var(--ink); background: var(--canvas); font: 15px/1.65 system-ui, -apple-system, "Segoe UI", sans-serif; }}
    header {{ padding: 30px max(24px, calc((100vw - 1100px) / 2)); color: white; background: #153c35; }}
    header h1 {{ margin: 0; font-size: clamp(24px, 4vw, 34px); line-height: 1.25; }}
    header p {{ margin: 8px 0 0; color: #c4d9d3; }}
    main {{ max-width: 1100px; margin: 26px auto; padding: 0 24px; }}
    h2 {{ margin: 0 0 8px; font-size: 20px; }}
    h3 {{ margin: 0 0 8px; font-size: 16px; }}
    code {{ font-family: ui-monospace, SFMono-Regular, Consolas, monospace; overflow-wrap: anywhere; }}
    .api-list {{ display: grid; gap: 14px; }}
    .class-card, .function {{ min-width: 0; padding: 20px; background: var(--paper); border: 1px solid var(--line); border-radius: 10px; }}
    .class-card h2 code, .function h3 code {{ color: #0b5548; font-size: 15px; font-weight: 650; }}
    .function {{ margin-top: 10px; padding: 14px; background: #f7faf8; }}
    .members {{ margin-top: 18px; padding-top: 12px; border-top: 1px solid var(--line); }}
    .members h4 {{ margin: 0 0 8px; color: var(--muted); font-size: 13px; }}
    .parameters {{ margin: 8px 0; color: var(--muted); }}
    .parameters code {{ color: var(--ink); }}
    .description {{ margin: 7px 0; white-space: pre-wrap; }}
    .location {{ margin: 8px 0 0; color: var(--muted); font-size: 13px; }}
    .source-link {{ color: var(--accent); font-variant-numeric: tabular-nums; text-decoration: none; }}
    .source-link:hover {{ text-decoration: underline; }}
    .source-panel {{ margin-top: 30px; padding: 18px; background: #172a26; color: #e2eee9; border-radius: 10px; }}
    .source-panel > summary {{ cursor: pointer; font-weight: 700; }}
    .source-file {{ margin-top: 18px; }}
    .source-file h3 {{ color: #c4d9d3; }}
    pre {{ max-width: 100%; overflow: auto; padding: 12px; background: #10201d; border-radius: 7px; font: 13px/1.55 ui-monospace, SFMono-Regular, Consolas, monospace; }}
    .code-line {{ display: block; min-height: 1.55em; scroll-margin-top: 16px; }}
    .code-line:target {{ background: #365e53; }}
    .line-number {{ display: inline-block; width: 4.5em; padding-right: 1em; color: #93aaa2; text-align: right; user-select: none; }}
    .empty {{ padding: 20px; background: white; border: 1px solid var(--line); border-radius: 10px; }}
    @media (max-width: 680px) {{ main {{ padding: 0 14px; }} .class-card {{ padding: 14px; }} }}
  </style>
</head>
<body>
  <header>
    <h1>模块接口速查</h1>
    <p>{_escape(module["name"])} · {len(classes)} 个公开类 · {len(functions)} 个公开函数</p>
  </header>
  <main>
    <section aria-labelledby="api-heading">
      <h2 id="api-heading">公开接口</h2>
      <div class="api-list">{cards}</div>
    </section>
    <details class="source-panel" open>
      <summary>源码位置（点击接口位置可跳转到对应行）</summary>
      {_render_sources(sources)}
    </details>
  </main>
</body>
</html>
"""


def generate_module_reference(
    project: str | Path, module: str, output: str | Path
) -> Path:
    """Index ``project`` and write a standalone HTML reference for ``module``."""
    root = Path(project).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"项目目录不存在：{root}")
    requested = module.strip()
    if not requested:
        raise ValueError("模块名称不能为空")
    index = index_project(root)
    selected = next(
        (
            item
            for item in index["modules"]
            if item.get("id") == requested or item.get("name") == requested
        ),
        None,
    )
    if selected is None:
        raise ValueError(f"索引中找不到模块：{requested}")

    public = _public_symbols(selected, index)
    source_paths = {str(selected["path"])}
    source_paths.update(str(item["path"]) for item in public if item.get("path"))
    sources = {path: _safe_source(root, path)[1] for path in sorted(source_paths)}
    destination = Path(output).expanduser()
    if not destination.is_absolute():
        destination = Path.cwd() / destination
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        render_module_reference(
            selected, public, sources, all_symbols=index.get("symbols", [])
        ),
        encoding="utf-8",
    )
    return destination


__all__ = ["generate_module_reference", "render_module_reference"]
