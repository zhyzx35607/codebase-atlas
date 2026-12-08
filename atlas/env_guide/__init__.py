"""Static environment-variable reports for Python projects."""

from __future__ import annotations

import ast
import html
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


def _literal(node: ast.AST | None) -> tuple[bool, Any]:
    if isinstance(node, ast.Constant) and isinstance(
        node.value, (str, int, float, bool, type(None))
    ):
        return True, node.value
    return False, None


def _display_literal(value: Any) -> str:
    return repr(value)


def _expression(node: ast.AST) -> str:
    return ast.unparse(node)


class _EnvironmentCollector(ast.NodeVisitor):
    """Collect the common os environment access forms without evaluating code."""

    def __init__(self, path: str, source: str) -> None:
        self.path = path
        self.lines = source.splitlines()
        self.os_names: set[str] = set()
        self.getenv_names: set[str] = set()
        self.environ_names: set[str] = set()
        self.environ_aliases: set[str] = set()
        self.variables: dict[str, dict[str, Any]] = {}
        self.dynamic: list[dict[str, Any]] = []

    def _source_line(self, node: ast.AST) -> str:
        line = getattr(node, "lineno", 1)
        return self.lines[line - 1].strip() if 0 < line <= len(self.lines) else ""

    def _use(
        self,
        node: ast.AST,
        name_node: ast.AST,
        access: str,
        default_node: ast.AST | None = None,
    ) -> None:
        known, name = _literal(name_node)
        has_default, default = _literal(default_node)
        use = {
            "path": self.path,
            "line": getattr(node, "lineno", 1),
            "access": access,
            "source": self._source_line(node),
        }
        if not known or not isinstance(name, str) or not name:
            use["expression"] = _expression(name_node)
            use["has_literal_default"] = has_default
            if has_default:
                use["default"] = _display_literal(default)
            self.dynamic.append(use)
            return

        record = self.variables.setdefault(
            name,
            {"name": name, "defaults": [], "uses": []},
        )
        if has_default:
            rendered = _display_literal(default)
            if rendered not in record["defaults"]:
                record["defaults"].append(rendered)
        use["has_literal_default"] = has_default
        if has_default:
            use["default"] = _display_literal(default)
        record["uses"].append(use)

    def visit_Import(self, node: ast.Import) -> None:
        for item in node.names:
            if item.name == "os":
                self.os_names.add(item.asname or "os")

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module != "os":
            return
        for item in node.names:
            local = item.asname or item.name
            if item.name == "getenv":
                self.getenv_names.add(local)
            elif item.name == "environ":
                self.environ_names.add(local)

    def visit_Assign(self, node: ast.Assign) -> None:
        value = node.value
        if (
            isinstance(value, ast.Attribute)
            and value.attr == "environ"
            and isinstance(value.value, ast.Name)
            and value.value.id in self.os_names
        ):
            self.environ_aliases.update(
                target.id for target in node.targets if isinstance(target, ast.Name)
            )
        for target in node.targets:
            if (
                isinstance(target, ast.Name)
                and isinstance(value, ast.Name)
                and value.id in self.environ_names | self.environ_aliases
            ):
                self.environ_aliases.add(target.id)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        access: str | None = None
        if isinstance(func, ast.Attribute) and func.attr == "getenv":
            if isinstance(func.value, ast.Name) and func.value.id in self.os_names:
                access = "os.getenv"
        elif isinstance(func, ast.Name) and func.id in self.getenv_names:
            access = "getenv"
        elif isinstance(func, ast.Attribute) and func.attr == "get":
            base = func.value
            if isinstance(base, ast.Attribute) and base.attr == "environ":
                if isinstance(base.value, ast.Name) and base.value.id in self.os_names:
                    access = "os.environ.get"
            elif isinstance(base, ast.Name) and base.id in (
                self.environ_names | self.environ_aliases
            ):
                access = "environ.get"
        if access:
            keywords = {
                keyword.arg: keyword.value for keyword in node.keywords if keyword.arg
            }
            name_node = node.args[0] if node.args else keywords.get("key")
            default = node.args[1] if len(node.args) > 1 else None
            for keyword in node.keywords:
                if keyword.arg == "default":
                    default = keyword.value
            if name_node is not None:
                self._use(node, name_node, access, default)
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        value = node.value
        is_environ = (
            isinstance(value, ast.Attribute)
            and value.attr == "environ"
            and isinstance(value.value, ast.Name)
            and value.value.id in self.os_names
        ) or (
            isinstance(value, ast.Name)
            and value.id in (self.environ_names | self.environ_aliases)
        )
        if is_environ:
            self._use(node, node.slice, "os.environ[]")
        self.generic_visit(node)


def analyze(project: str | Path) -> dict[str, Any]:
    """Scan Python source for statically named os environment reads."""
    root = Path(project).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"项目目录不存在：{root}")

    variables: dict[str, dict[str, Any]] = {}
    dynamic: list[dict[str, Any]] = []
    for source_path in sorted(root.rglob("*.py")):
        relative = source_path.relative_to(root)
        if any(part in _SKIP_DIRS for part in relative.parts):
            continue
        source = source_path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=str(relative))
        except SyntaxError:
            continue
        collector = _EnvironmentCollector(relative.as_posix(), source)
        collector.visit(tree)
        for name, item in collector.variables.items():
            record = variables.setdefault(
                name,
                {"name": name, "defaults": [], "uses": []},
            )
            for default in item["defaults"]:
                if default not in record["defaults"]:
                    record["defaults"].append(default)
            record["uses"].extend(item["uses"])
        dynamic.extend(collector.dynamic)

    entries = sorted(variables.values(), key=lambda item: item["name"])
    for item in entries:
        item["uses"].sort(key=lambda use: (use["path"], use["line"], use["access"]))
        item["default"] = ", ".join(item["defaults"]) if item["defaults"] else None
    dynamic.sort(key=lambda item: (item["path"], item["line"], item["access"]))
    return {
        "project": str(root),
        "project_name": root.name,
        "variables": entries,
        "dynamic": dynamic,
    }


def render_terminal(report: dict[str, Any]) -> str:
    lines = [f"环境变量配置清单：{report['project_name']}"]
    variables = report["variables"]
    if not variables and not report["dynamic"]:
        lines.append("未发现环境变量读取。")
    for item in variables:
        default = (
            item["default"] if item["default"] is not None else "未提供字面量默认值"
        )
        lines.append(f"\n{item['name']}  默认值：{default}")
        for use in item["uses"]:
            lines.append(f"  {use['path']}:{use['line']}  [{use['access']}]")
    if report["dynamic"]:
        lines.append("\n动态名称（无法静态确定）")
        for use in report["dynamic"]:
            default = (
                f"  字面量默认值：{use['default']}"
                if use["has_literal_default"]
                else "  未提供字面量默认值"
            )
            lines.append(
                f"  {use['path']}:{use['line']}  [{use['access']}] {use['expression']}{default}"
            )
    return "\n".join(lines) + "\n"


def render_env_example(report: dict[str, Any]) -> str:
    lines = ["# 请将占位值替换为项目实际配置；本文件不读取当前进程环境或已有 .env。"]
    lines.extend(f"{item['name']}=请替换为实际值" for item in report["variables"])
    return "\n".join(lines) + "\n"


_STYLE = """
body{max-width:64rem;margin:2rem auto;padding:0 1rem;color:#1d2b3a;font:16px/1.55 system-ui,sans-serif}
header{border-bottom:3px solid #167c72;padding-bottom:1rem}h1,h2{line-height:1.2}
code,pre{font-family:ui-monospace,SFMono-Regular,Consolas,monospace}code{overflow-wrap:anywhere}
ul{padding-left:1.4rem}.variable,.dynamic{border-top:1px solid #d7e0e8;padding:.8rem 0}
.meta{color:#4f6173}.locations{margin:.4rem 0}.source{white-space:pre-wrap;background:#f2f5f8;padding:.35rem .55rem}
a{color:#1557a6}a:focus-visible{outline:2px solid #1557a6;outline-offset:2px}
.dynamic h3{color:#87440b}@media(max-width:36rem){body{margin:1rem auto}}
"""


def render_html(report: dict[str, Any]) -> str:
    esc = html.escape
    title = esc(report["project_name"])
    parts = [
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{title} · 环境变量配置指南</title><style>{_STYLE}</style></head><body>",
        f"<header><p>CODEBASE ATLAS · 环境变量配置指南</p><h1>{title}</h1>",
        "<p>变量名来自源码静态扫描。报告不会读取进程环境或已有 .env 文件。</p></header><main>",
        f"<section><h2>已识别变量（{len(report['variables'])}）</h2>",
    ]
    if not report["variables"]:
        parts.append("<p>未发现静态命名的环境变量读取。</p>")
    for item in report["variables"]:
        default = (
            item["default"] if item["default"] is not None else "未提供字面量默认值"
        )
        parts.append(
            f'<article class="variable"><h3><code>{esc(item["name"])}</code></h3>'
            f'<p class="meta">源码字面量默认值：<code>{esc(default)}</code></p><ul class="locations">'
        )
        for use in item["uses"]:
            location = Path(report["project"], use["path"]).resolve().as_uri()
            href = f"{location}#L{use['line']}"
            parts.append(
                f'<li><a href="{esc(href, quote=True)}"><code>{esc(use["path"])}:{use["line"]}</code></a>'
                f" · <code>{esc(use['access'])}</code>"
                f'<pre class="source"><code>{esc(use["source"])}</code></pre></li>'
            )
        parts.append("</ul></article>")
    parts.append("</section>")
    if report["dynamic"]:
        parts.append(
            f"<section><h2>动态名称（无法静态确定，{len(report['dynamic'])} 处）</h2>"
        )
        for use in report["dynamic"]:
            location = Path(report["project"], use["path"]).resolve().as_uri()
            href = f"{location}#L{use['line']}"
            parts.append(
                f'<article class="dynamic"><h3>无法静态确定变量名</h3>'
                f'<p><a href="{esc(href, quote=True)}"><code>{esc(use["path"])}:{use["line"]}</code></a>'
                f" · <code>{esc(use['access'])}</code> · 名称表达式：<code>{esc(use['expression'])}</code></p>"
                f'<p class="meta">源码字面量默认值：<code>{esc(use.get("default", "未提供字面量默认值"))}</code></p>'
                f'<pre class="source"><code>{esc(use["source"])}</code></pre></article>'
            )
        parts.append("</section>")
    parts.extend(["</main></body></html>", ""])
    return "\n".join(parts)


def write_reports(report: dict[str, Any], output: str | Path) -> tuple[Path, Path]:
    """Write the editable dotenv template and offline clickable HTML guide."""
    destination = Path(output).expanduser()
    destination.mkdir(parents=True, exist_ok=True)
    example = destination / ".env.example"
    guide = destination / "index.html"
    example.write_text(render_env_example(report), encoding="utf-8")
    guide.write_text(render_html(report), encoding="utf-8")
    return example, guide
