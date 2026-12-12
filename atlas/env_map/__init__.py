"""Static environment-variable maps for Python projects."""

from __future__ import annotations

import ast
import html
import re
import tokenize
from pathlib import Path
from typing import Any

_SKIP_DIRS = {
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
_SENSITIVE_NAME = re.compile(
    r"(?:secret|token|password|passwd|credential|private[_-]?key|api[_-]?key|auth[_-]?key)",
    re.IGNORECASE,
)
_SENSITIVE_VALUE = re.compile(
    r"(?:-----BEGIN [A-Z ]*PRIVATE KEY-----|\bsk-[A-Za-z0-9_-]{12,}|\bgh[pousr]_[A-Za-z0-9]{16,}|\bAKIA[A-Z0-9]{16}\b|\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.)"
)


def _literal(node: ast.AST | None) -> tuple[bool, Any]:
    if node is None:
        return False, None
    try:
        value = ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return False, None
    if isinstance(value, (str, int, float, bool, type(None))):
        return True, value
    return False, None


def _safe_default(name: str, value: Any) -> bool:
    if _SENSITIVE_NAME.search(name):
        return False
    return not (isinstance(value, str) and _SENSITIVE_VALUE.search(value))


def _display(value: Any) -> str:
    return repr(value)


def _expression(node: ast.AST) -> str:
    return ast.unparse(node)


def _is_name(node: ast.AST, names: set[str]) -> bool:
    return isinstance(node, ast.Name) and node.id in names


class _EnvironmentCollector(ast.NodeVisitor):
    """Collect common ``os`` environment reads without evaluating Python code."""

    def __init__(self, tree: ast.Module, path: str, source: str) -> None:
        self.path = path
        self.source_bytes = source.encode("utf-8")
        self.source_line_offsets = [0]
        for line in source.splitlines(keepends=True):
            self.source_line_offsets.append(
                self.source_line_offsets[-1] + len(line.encode("utf-8"))
            )
        self.os_names: set[str] = set()
        self.getenv_names: set[str] = set()
        self.environ_names: set[str] = set()
        self.environ_aliases: set[str] = set()
        self.variables: dict[str, dict[str, Any]] = {}
        self.dynamic: list[dict[str, Any]] = []

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for item in node.names:
                    if item.name == "os":
                        self.os_names.add(item.asname or "os")
            elif isinstance(node, ast.ImportFrom) and node.module == "os":
                for item in node.names:
                    local = item.asname or item.name
                    if item.name == "getenv":
                        self.getenv_names.add(local)
                    elif item.name == "environ":
                        self.environ_names.add(local)

        assignments = [
            node
            for node in ast.walk(tree)
            if isinstance(node, (ast.Assign, ast.AnnAssign))
        ]
        changed = True
        while changed:
            changed = False
            for node in assignments:
                value = node.value
                if value is None:
                    continue
                is_os_environ = (
                    isinstance(value, ast.Attribute)
                    and value.attr == "environ"
                    and _is_name(value.value, self.os_names)
                )
                is_environ_alias = _is_name(
                    value, self.environ_names | self.environ_aliases
                )
                if not (is_os_environ or is_environ_alias):
                    continue
                targets = (
                    node.targets if isinstance(node, ast.Assign) else [node.target]
                )
                for target in targets:
                    if (
                        isinstance(target, ast.Name)
                        and target.id not in self.environ_aliases
                    ):
                        self.environ_aliases.add(target.id)
                        changed = True

    def _source_expression(
        self,
        node: ast.AST,
        default_node: ast.AST | None,
        hide_default: bool,
    ) -> str:
        start = self.source_line_offsets[node.lineno - 1] + node.col_offset
        end = self.source_line_offsets[node.end_lineno - 1] + node.end_col_offset
        expression = self.source_bytes[start:end]
        if hide_default and default_node is not None:
            default_start = (
                self.source_line_offsets[default_node.lineno - 1]
                + default_node.col_offset
                - start
            )
            default_end = (
                self.source_line_offsets[default_node.end_lineno - 1]
                + default_node.end_col_offset
                - start
            )
            expression = (
                expression[:default_start]
                + "'[敏感默认值已隐藏]'".encode()
                + expression[default_end:]
            )
        return expression.decode("utf-8").strip()

    def _use(
        self,
        node: ast.AST,
        name_node: ast.AST,
        access: str,
        default_node: ast.AST | None = None,
    ) -> None:
        known_name, name = _literal(name_node)
        has_default = default_node is not None
        known_default, default_value = _literal(default_node)
        known_sensitive_name = (
            known_name and isinstance(name, str) and bool(_SENSITIVE_NAME.search(name))
        )
        hidden_default = bool(known_sensitive_name)
        use: dict[str, Any] = {
            "path": self.path,
            "line": getattr(node, "lineno", 1),
            "access": access,
            "source": "",
            "has_default": has_default,
            "default_value": None,
        }
        if has_default:
            if known_default and isinstance(
                default_value, (str, int, float, bool, type(None))
            ):
                if _safe_default(
                    name if known_name and isinstance(name, str) else "", default_value
                ):
                    use["default_value"] = _display(default_value)
                    use["default_status"] = "字面量"
                else:
                    use["default_status"] = "敏感字面量已隐藏"
                    hidden_default = True
            else:
                use["default_status"] = "默认表达式无法静态确认"
        else:
            use["default_status"] = "未提供默认表达式"

        if not known_name or not isinstance(name, str) or not name:
            use["expression"] = _expression(name_node)
            use["source"] = self._source_expression(node, default_node, hidden_default)
            self.dynamic.append(use)
            return

        use["source"] = self._source_expression(node, default_node, hidden_default)
        record = self.variables.setdefault(
            name,
            {"name": name, "uses": []},
        )
        record["uses"].append(use)

    def visit_Call(self, node: ast.Call) -> None:
        function = node.func
        access: str | None = None
        if isinstance(function, ast.Attribute) and function.attr == "getenv":
            if _is_name(function.value, self.os_names):
                access = "os.getenv"
        elif isinstance(function, ast.Name) and function.id in self.getenv_names:
            access = "getenv"
        elif isinstance(function, ast.Attribute) and function.attr == "get":
            base = function.value
            if isinstance(base, ast.Attribute) and base.attr == "environ":
                if _is_name(base.value, self.os_names):
                    access = "os.environ.get"
            elif _is_name(base, self.environ_names | self.environ_aliases):
                access = "environ.get"

        if access:
            keywords = {
                keyword.arg: keyword.value for keyword in node.keywords if keyword.arg
            }
            name_node = node.args[0] if node.args else keywords.get("key")
            default_node = node.args[1] if len(node.args) > 1 else None
            if "default" in keywords:
                default_node = keywords["default"]
            if name_node is not None:
                self._use(node, name_node, access, default_node)
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        if not isinstance(node.ctx, ast.Load):
            self.generic_visit(node)
            return
        value = node.value
        is_environ = (
            isinstance(value, ast.Attribute)
            and value.attr == "environ"
            and _is_name(value.value, self.os_names)
        ) or _is_name(value, self.environ_names | self.environ_aliases)
        if is_environ:
            self._use(node, node.slice, "os.environ[]")
        self.generic_visit(node)


def analyze(
    project: str | Path, *, source_paths: set[str] | None = None
) -> dict[str, Any]:
    """Scan Python source statically for environment-variable reads."""
    root = Path(project).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"项目目录不存在：{root}")

    variables: dict[str, dict[str, Any]] = {}
    dynamic: list[dict[str, Any]] = []
    paths = (
        sorted(root.rglob("*.py"))
        if source_paths is None
        else sorted(root / path for path in source_paths if Path(path).suffix == ".py")
    )
    for source_path in paths:
        if source_path.is_symlink():
            continue
        try:
            relative = source_path.resolve().relative_to(root)
        except ValueError:
            continue
        if any(part in _SKIP_DIRS for part in relative.parts):
            continue
        try:
            with tokenize.open(source_path) as source_file:
                source = source_file.read()
        except (OSError, SyntaxError, UnicodeError, LookupError):
            continue
        try:
            tree = ast.parse(source, filename=relative.as_posix())
        except SyntaxError:
            continue
        collector = _EnvironmentCollector(tree, relative.as_posix(), source)
        collector.visit(tree)
        for name, item in collector.variables.items():
            record = variables.setdefault(name, {"name": name, "uses": []})
            record["uses"].extend(item["uses"])
        dynamic.extend(collector.dynamic)

    entries = sorted(variables.values(), key=lambda item: item["name"])
    for item in entries:
        item["uses"].sort(key=lambda use: (use["path"], use["line"], use["access"]))
    dynamic.sort(key=lambda use: (use["path"], use["line"], use["access"]))
    return {
        "project": str(root),
        "project_name": root.name,
        "variables": entries,
        "dynamic": dynamic,
    }


def _default_text(use: dict[str, Any]) -> str:
    status = use["default_status"]
    if status == "字面量":
        return f"{status}：{use['default_value']}"
    return status


def render_terminal(report: dict[str, Any]) -> str:
    lines = [
        f"环境变量源码清单：{report['project_name']}",
        "仅扫描 Python 源码，不读取 `.env` 或进程环境值。敏感默认值内容会隐藏。",
    ]
    if not report["variables"] and not report["dynamic"]:
        lines.append("未发现环境变量读取。")
    for item in report["variables"]:
        lines.append(f"\n{item['name']}")
        for use in item["uses"]:
            lines.append(
                f"  {use['path']}:{use['line']}  [{use['access']}]  默认值：{_default_text(use)}"
            )
    if report["dynamic"]:
        lines.append(f"\n待人工确认的动态变量名（{len(report['dynamic'])} 处）")
        for use in report["dynamic"]:
            lines.append(
                f"  {use['path']}:{use['line']}  [{use['access']}] "
                f"{use['expression']}  默认值：{_default_text(use)}"
            )
    return "\n".join(lines) + "\n"


def _source_href(report: dict[str, Any], use: dict[str, Any]) -> str:
    source = Path(report["project"], use["path"]).resolve().as_uri()
    return f"{source}#L{use['line']}"


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# {report['project_name']} 环境变量源码清单",
        "",
        "本清单来自 Python 源码静态扫描，不读取 `.env` 文件或进程环境变量值。敏感默认值内容会隐藏。",
        "",
    ]
    if report["variables"]:
        lines.extend(["## 已确定的变量", ""])
        for item in report["variables"]:
            lines.extend([f"### `{item['name']}`", ""])
            for use in item["uses"]:
                href = _source_href(report, use)
                location = f"[{use['path']}:{use['line']}]({href})"
                lines.append(
                    f"- {location} · `{use['access']}` · 默认值：`{_default_text(use)}`"
                )
            lines.append("")
    else:
        lines.extend(["## 已确定的变量", "", "未发现静态确定的环境变量名。", ""])
    if report["dynamic"]:
        lines.extend([f"## 待人工确认的动态变量名（{len(report['dynamic'])} 处）", ""])
        for use in report["dynamic"]:
            href = _source_href(report, use)
            location = f"[{use['path']}:{use['line']}]({href})"
            lines.append(
                f"- {location} · `{use['access']}` · 名称表达式 `{use['expression']}`"
                f" · 默认值：`{_default_text(use)}`"
            )
        lines.append("")
    return "\n".join(lines)


_STYLE = """
body{max-width:72rem;margin:2rem auto;padding:0 1rem;color:#1e2d3b;font:16px/1.55 system-ui,sans-serif}
header{border-bottom:3px solid #167c72;padding-bottom:1rem}h1,h2{line-height:1.2}
code,pre,input{font-family:ui-monospace,SFMono-Regular,Consolas,monospace}code{overflow-wrap:anywhere}
input{box-sizing:border-box;width:min(100%,34rem);padding:.65rem;border:1px solid #8092a1;border-radius:.25rem}
.variable,.dynamic{border-top:1px solid #d7e0e8;padding:.8rem 0}
.source{white-space:pre-wrap;background:#f2f5f8;padding:.35rem .55rem}a{color:#1557a6}
a:focus-visible,input:focus-visible{outline:2px solid #1557a6;outline-offset:2px}
.dynamic h3{color:#87440b}@media(max-width:36rem){body{margin:1rem auto}}
"""


def render_html(report: dict[str, Any]) -> str:
    escape = html.escape
    title = escape(report["project_name"])
    parts = [
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{title} · 环境变量源码清单</title><style>{_STYLE}</style></head><body>",
        f"<header><h1>{title} 的环境变量源码清单</h1>",
        "<p>仅扫描 Python 源码，不读取 `.env` 文件或进程环境变量值。敏感默认值内容会隐藏。</p>",
        '<label for="search">搜索变量、读取方式或源码位置</label><br>',
        '<input id="search" type="search" placeholder="例如：DATABASE_URL">',
        "</header><main>",
        f"<section><h2>已确定的变量（{len(report['variables'])}）</h2>",
    ]
    if not report["variables"]:
        parts.append("<p>未发现静态确定的环境变量名。</p>")
    for item in report["variables"]:
        searchable = escape(
            " ".join(
                [item["name"]]
                + [
                    f"{use['access']} {use['path']} {use['source']}"
                    for use in item["uses"]
                ]
            ).casefold(),
            quote=True,
        )
        parts.append(
            f'<article class="variable" data-search="{searchable}">'
            f"<h3><code>{escape(item['name'])}</code></h3><ul>"
        )
        for use in item["uses"]:
            href = escape(_source_href(report, use), quote=True)
            parts.append(
                f'<li><a href="{href}"><code>{escape(use["path"])}:{use["line"]}</code></a>'
                f" · <code>{escape(use['access'])}</code> · 默认值：<code>{escape(_default_text(use))}</code>"
                f'<pre class="source"><code>{escape(use["source"])}</code></pre></li>'
            )
        parts.append("</ul></article>")
    parts.append("</section>")
    if report["dynamic"]:
        parts.append(
            f"<section><h2>待人工确认的动态变量名（{len(report['dynamic'])} 处）</h2>"
        )
        for use in report["dynamic"]:
            searchable = escape(
                f"{use['expression']} {use['access']} {use['path']} {use['source']}".casefold(),
                quote=True,
            )
            href = escape(_source_href(report, use), quote=True)
            parts.append(
                f'<article class="dynamic" data-search="{searchable}"><h3>无法静态确定变量名</h3>'
                f'<p><a href="{href}"><code>{escape(use["path"])}:{use["line"]}</code></a>'
                f" · <code>{escape(use['access'])}</code> · 名称表达式：<code>{escape(use['expression'])}</code>"
                f" · 默认值：<code>{escape(_default_text(use))}</code></p>"
                f'<pre class="source"><code>{escape(use["source"])}</code></pre></article>'
            )
        parts.append("</section>")
    parts.extend(
        [
            "</main><script>",
            'const search = document.getElementById("search");',
            'search.addEventListener("input", () => {',
            "  const query = search.value.trim().toLocaleLowerCase();",
            '  document.querySelectorAll("article[data-search]").forEach((article) => {',
            "    article.hidden = !article.dataset.search.includes(query);",
            "  });",
            "});",
            "</script></body></html>",
            "",
        ]
    )
    return "\n".join(parts)


def write_reports(report: dict[str, Any], output: str | Path) -> tuple[Path, Path]:
    """Write a searchable offline HTML report and a Markdown inventory."""
    destination = Path(output).expanduser()
    destination.mkdir(parents=True, exist_ok=True)
    html_report = destination / "index.html"
    markdown_report = destination / "env-map.md"
    html_report.write_text(render_html(report), encoding="utf-8")
    markdown_report.write_text(render_markdown(report), encoding="utf-8")
    return html_report, markdown_report
