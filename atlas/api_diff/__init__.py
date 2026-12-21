"""Compare public Python and Rust APIs between two Git commits."""

from __future__ import annotations

import ast
import io
import re
import subprocess
import tokenize
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import quote, urlsplit, urlunsplit

from codebase_atlas.indexer import (
    _module_name,
    _rust_block_end,
    _rust_crate_root,
    _rust_module_name,
    parse_module,
    parse_rust_module,
)
from .render import render_terminal


def _git(repo: Path, *args: str, input: bytes | None = None) -> bytes:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        input=input,
        capture_output=True,
        check=False,
        timeout=60,
    )
    if result.returncode:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(message or "Git 无法读取指定版本。")
    return result.stdout


def _commit(repo: Path, ref: str) -> str:
    try:
        return (
            _git(
                repo,
                "rev-parse",
                "--verify",
                "--end-of-options",
                f"{ref}^{{commit}}",
            )
            .decode()
            .strip()
        )
    except ValueError as error:
        raise ValueError(f"无法解析 Git 版本 {ref!r}：{error}") from error


def _normalise_paths(
    paths: Iterable[str | Path] | str | Path | None,
) -> tuple[str, ...] | None:
    if paths is None:
        return None
    requested_paths = [paths] if isinstance(paths, (str, Path)) else list(paths)
    if not requested_paths:
        raise ValueError("至少需要指定一个源码路径。")

    scopes: set[str] = set()
    for requested in requested_paths:
        raw_path = str(requested).replace("\\", "/")
        if raw_path.startswith("/") or re.match(r"^[A-Za-z]:", raw_path):
            raise ValueError(f"源码路径必须是仓库相对路径：{requested}")
        parts = [part for part in raw_path.split("/") if part not in {"", "."}]
        if ".." in parts:
            raise ValueError(f"源码路径不能包含 '..'：{requested}")
        scopes.add("/".join(parts) or ".")

    ordered_scopes = sorted(scopes)
    return tuple(
        scope
        for scope in ordered_scopes
        if not any(
            parent == "." or scope.startswith(parent + "/")
            for parent in ordered_scopes
            if parent != scope
        )
    )


def _path_in_scopes(path: str, scopes: tuple[str, ...] | None) -> bool:
    return scopes is None or any(
        scope == "." or path == scope or path.startswith(scope + "/")
        for scope in scopes
    )


def _source_files(
    repo: Path, commit: str, paths: tuple[str, ...] | None = None
) -> dict[str, bytes]:
    listing = _git(
        repo,
        "ls-tree",
        "-r",
        "-z",
        "--full-tree",
        "--format=%(objectname)%x09%(path)",
        commit,
    )
    entries: list[tuple[str, str]] = []
    for record in listing.split(b"\0"):
        if not record:
            continue
        try:
            object_id, raw_path = record.split(b"\t", 1)
            path = raw_path.decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            continue
        if Path(path).suffix not in {".py", ".rs"} or not _path_in_scopes(
            path, paths
        ):
            continue
        entries.append((object_id.decode("ascii"), path))

    if not entries:
        return {}
    batch = _git(
        repo,
        "cat-file",
        "--batch",
        input=("\n".join(item[0] for item in entries) + "\n").encode(),
    )
    files: dict[str, bytes] = {}
    offset = 0
    for _, path in entries:
        header_end = batch.find(b"\n", offset)
        if header_end < 0:
            raise ValueError("Git 返回了不完整的源码对象。")
        header = batch[offset:header_end].split()
        if len(header) < 3:
            raise ValueError("Git 返回了无效的源码对象。")
        size = int(header[2])
        content_start = header_end + 1
        content_end = content_start + size
        files[path] = batch[content_start:content_end]
        offset = content_end + 1
    return files


def _signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    value = f"{prefix} {node.name}({ast.unparse(node.args)})"
    if node.returns is not None:
        value += f" -> {ast.unparse(node.returns)}"
    return value


def _python_api(
    path: str,
    source: bytes,
    module_name: str,
    *,
    functions_only: bool = False,
    include_nested_classes: bool = False,
) -> list[dict[str, Any]]:
    module = parse_module(Path(path), module_name, source)
    if module.get("error"):
        return []
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(source).readline)
        text = source.decode(encoding)
        tree = ast.parse(text, filename=path)
    except (SyntaxError, UnicodeError):
        return []

    signatures: dict[tuple[str, str], str] = {}

    def collect_class(node: ast.ClassDef, parent: str = "") -> None:
        qualname = f"{parent}.{node.name}" if parent else node.name
        bases = [ast.unparse(base) for base in node.bases]
        keywords = [
            f"{keyword.arg}={ast.unparse(keyword.value)}"
            for keyword in node.keywords
        ]
        arguments = ", ".join([*bases, *keywords])
        signatures[("class", qualname)] = (
            f"class {qualname}({arguments})" if arguments else f"class {qualname}"
        )
        for member in node.body:
            if isinstance(member, ast.ClassDef) and include_nested_classes:
                collect_class(member, qualname)
            elif isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                signatures[("function", f"{qualname}.{member.name}")] = _signature(
                    member
                )

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            collect_class(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            signatures[("function", node.name)] = _signature(node)

    allowed = set(module.get("exports") or [])
    explicit_exports = module.get("exports") is not None
    symbols = []
    for symbol in module["symbols"]:
        kind = symbol["kind"]
        qualname = symbol["qualname"]
        if kind not in {"class", "function"} or (
            functions_only and kind != "function"
        ):
            continue
        pieces = qualname.split(".")
        top_level_name = pieces[0]
        public = (
            top_level_name in allowed
            if explicit_exports
            else not top_level_name.startswith("_")
        )
        if len(pieces) > 1:
            public = public and all(not name.startswith("_") for name in pieces[1:-1])
            public = public and (
                pieces[-1] == "__init__" or not pieces[-1].startswith("_")
            )
        signature = signatures.get((kind, qualname))
        if public and signature:
            symbols.append(
                {
                    "key": f"{module_name}:{qualname}",
                    "kind": "类" if kind == "class" else "函数",
                    "name": qualname,
                    "module": module_name,
                    "path": path,
                    "line": symbol["lineno"],
                    "signature": signature,
                    "language": "python",
                }
            )
    return symbols


def _rust_public(symbol: dict[str, Any], classes: dict[str, dict[str, Any]]) -> bool:
    source = str(symbol.get("source", ""))
    name = re.escape(str(symbol.get("name", "")))
    if symbol.get("kind") == "class":
        return bool(
            re.match(rf"\s*pub\s+(?:struct|enum|union|trait)\s+{name}\b", source)
        )
    if symbol.get("kind") == "function":
        owner, separator, _ = str(symbol.get("qualname", "")).rpartition(".")
        if separator:
            owner_symbol = classes.get(owner)
            if owner_symbol is None or not _rust_public(owner_symbol, classes):
                return False
            if re.match(r"\s*pub\s+trait\b", str(owner_symbol.get("source", ""))):
                return True
        return bool(
            re.match(
                rf"\s*pub\s+(?:(?:async|unsafe|const|extern\s+\"[^\"]+\")\s+)*fn\s+{name}\b",
                source,
            )
        )
    return False


def _rust_module_is_public(module: dict[str, Any], files: dict[str, bytes]) -> bool:
    parts = list(Path(str(module["path"])).parts)
    source_index = max(
        (index for index, part in enumerate(parts) if part == "src"), default=-1
    )
    prefix = Path(*parts[:source_index]) if source_index >= 0 else Path(*parts[:-1])
    source_root = prefix / "src" if source_index >= 0 else prefix
    module_parts = parts[source_index + 1 :] if source_index >= 0 else parts[:-1]
    if module_parts and Path(module_parts[-1]).suffix == ".rs":
        module_parts[-1] = Path(module_parts[-1]).stem
    if module_parts and module_parts[-1] == "main":
        return False
    if module_parts and module_parts[-1] in {"lib", "mod"}:
        module_parts.pop()
    if not module_parts:
        return (source_root / "lib.rs").as_posix() in files

    for depth, name in enumerate(module_parts):
        parent_parts = module_parts[:depth]
        parent_paths = (
            [source_root / "lib.rs"]
            if not parent_parts
            else [
                source_root / Path(*parent_parts).with_suffix(".rs"),
                source_root / Path(*parent_parts) / "mod.rs",
            ]
        )
        parent_source = next(
            (
                files[path.as_posix()].decode("utf-8", errors="replace")
                for path in parent_paths
                if path.as_posix() in files
            ),
            "",
        )
        if not re.search(rf"(?m)^\s*pub\s+mod\s+{re.escape(name)}\b", parent_source):
            return False
    return True


def _rust_signature(symbol: dict[str, Any]) -> str:
    source = str(symbol.get("source", "")).strip()
    name = re.escape(str(symbol.get("name", "")))
    if symbol.get("kind") == "class":
        match = re.match(
            rf"(?:pub(?:\([^)]*\))?\s+)?(?:struct|enum|union|trait)\s+{name}\b[^{{;]*",
            source,
        )
        if not match:
            return f"{symbol['name']}"
        signature = re.sub(r"\s+", " ", match.group(0)).strip()
        declaration = re.search(r"\b(struct|enum|union|trait)\b", signature)
        if declaration and declaration.group(1) != "trait":
            opening = source.find("{", match.end())
            if opening >= 0:
                end = _rust_block_end(source, opening)
                body = source[opening + 1 : end - 1]
                body = re.sub(r"//[^\n]*|/\*.*?\*/", "", body, flags=re.DOTALL)
                signature += f" {{{' '.join(body.split()).rstrip(',')}}}"
        return signature
    match = re.search(
        rf"^(?:pub(?:\([^)]*\))?\s+)?(?:(?:async|unsafe|const|extern\s+\"[^\"]+\")\s+)*fn\s+{name}\b[^{{;]*",
        source,
        flags=re.MULTILINE,
    )
    return (
        re.sub(r"\s+", " ", match.group(0)).strip() if match else f"fn {symbol['name']}"
    )


def _api(
    files: dict[str, bytes],
    root_name: str,
    *,
    include_rust: bool = True,
    python_functions_only: bool = False,
    rust_visibility_files: dict[str, bytes] | None = None,
) -> dict[str, dict[str, Any]]:
    python_files = [
        (path, source) for path, source in files.items() if path.endswith(".py")
    ]
    rust_files = [
        (path, source) for path, source in files.items() if path.endswith(".rs")
    ]
    modules: list[dict[str, Any]] = []
    for path, source in python_files:
        relative = Path(path)
        modules.append(
            parse_module(relative, _module_name(relative, root_name), source)
        )

    rust_relatives = [Path(path) for path, _ in rust_files]
    crates = {
        _rust_crate_root(path, root_name)
        for path in rust_relatives
        if path.suffix == ".rs" and path.stem == "lib" and path.parent.name == "src"
    }
    for path, source in rust_files:
        relative = Path(path)
        crate_root = _rust_crate_root(relative, root_name)
        module_name = _rust_module_name(
            relative, root_name, has_library_root=crate_root in crates
        )
        modules.append(parse_rust_module(relative, module_name, crate_root, source))

    api: dict[str, dict[str, Any]] = {}
    for path, source in python_files:
        module_name = _module_name(Path(path), root_name)
        for symbol in _python_api(
            path,
            source,
            module_name,
            functions_only=python_functions_only,
            include_nested_classes=python_functions_only,
        ):
            api[symbol["key"]] = symbol
    if not include_rust:
        return api
    visibility_files = rust_visibility_files or files
    for module in modules:
        if module.get("language") != "rust":
            continue
        if not _rust_module_is_public(module, visibility_files):
            continue
        classes = {
            str(symbol["name"]): symbol
            for symbol in module.get("symbols", [])
            if symbol.get("kind") == "class"
        }
        for symbol in module.get("symbols", []):
            if symbol.get("kind") not in {"function", "class"} or not _rust_public(
                symbol, classes
            ):
                continue
            qualname = str(symbol["qualname"])
            item = {
                "key": f"{module['name']}:{qualname}",
                "kind": "类" if symbol["kind"] == "class" else "函数",
                "name": qualname,
                "module": module["name"],
                "path": symbol["path"],
                "line": symbol["lineno"],
                "signature": _rust_signature(symbol),
                "language": "rust",
            }
            api[item["key"]] = item
    return api


def _remote_url(repo: Path) -> str | None:
    try:
        raw = _git(repo, "remote", "get-url", "origin").decode().strip()
    except (ValueError, OSError, subprocess.TimeoutExpired):
        return None
    match = re.fullmatch(r"git@([^:]+):(.+)", raw)
    if match:
        raw = f"https://{match.group(1)}/{match.group(2)}"
    parsed = urlsplit(raw)
    if parsed.hostname not in {"github.com", "gitlab.com", "bitbucket.org"}:
        return None
    path = parsed.path.removesuffix(".git").rstrip("/")
    if not path or path == "/":
        return None
    return urlunsplit(("https", parsed.netloc, path, "", ""))


def _source_uri(
    repo: Path, remote: str | None, commit: str, path: str, line: int
) -> str:
    if not remote:
        return f"{(repo / path).as_uri()}#L{line}"
    encoded_path = quote(path, safe="/")
    host = urlsplit(remote).hostname
    if host == "bitbucket.org":
        return f"{remote}/src/{commit}/{encoded_path}#lines-{line}"
    return f"{remote}/blob/{commit}/{encoded_path}#L{line}"


def _location(
    symbol: dict[str, Any] | None,
    repo: Path,
    commit: str,
    remote: str | None,
) -> dict[str, Any] | None:
    if symbol is None:
        return None
    return {
        "path": symbol["path"],
        "line": symbol["line"],
        "signature": symbol["signature"],
        "commit": commit,
        "source_uri": _source_uri(repo, remote, commit, symbol["path"], symbol["line"]),
    }


def _compare(
    repo: str | Path,
    base: str,
    head: str,
    *,
    paths: Iterable[str | Path] | str | Path | None = None,
    python_only: bool = False,
) -> dict[str, Any]:
    project = Path(repo).expanduser().resolve()
    report: dict[str, Any] = {
        "available": False,
        "reason": None,
        "repo": str(project),
        "base": {"ref": base, "commit": None},
        "head": {"ref": head, "commit": None},
        "changes": [],
    }
    if not project.is_dir():
        report["reason"] = f"仓库目录不存在：{project}"
        return report
    try:
        scopes = _normalise_paths(paths)
        root = Path(
            _git(project, "rev-parse", "--show-toplevel").decode().strip()
        ).resolve()
        base_commit = _commit(root, base)
        head_commit = _commit(root, head)
        base_files = _source_files(root, base_commit, scopes)
        head_files = _source_files(root, head_commit, scopes)
        rust_visibility_files = None
        if scopes is not None and not python_only:
            rust_visibility_files = _source_files(root, base_commit)
        base_api = _api(
            base_files,
            root.name,
            include_rust=not python_only,
            python_functions_only=python_only,
            rust_visibility_files=rust_visibility_files,
        )
        if scopes is not None and not python_only:
            rust_visibility_files = _source_files(root, head_commit)
        head_api = _api(
            head_files,
            root.name,
            include_rust=not python_only,
            python_functions_only=python_only,
            rust_visibility_files=rust_visibility_files,
        )
        remote = _remote_url(root)
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        report["reason"] = str(error)
        return report

    report["repo"] = str(root)
    report["available"] = True
    report["base"]["commit"] = base_commit
    report["head"]["commit"] = head_commit
    changes = []
    for key in sorted(base_api.keys() | head_api.keys()):
        old = base_api.get(key)
        new = head_api.get(key)
        if old is None:
            change = "新增"
        elif new is None:
            change = "删除"
        elif old["signature"] != new["signature"]:
            change = "签名变化"
        else:
            continue
        effective = new or old
        base_location = _location(old, root, base_commit, remote)
        head_location = _location(new, root, head_commit, remote)
        location = head_location or base_location
        changes.append(
            {
                "change": change,
                "kind": effective["kind"],
                "name": effective["name"],
                "module": effective["module"],
                "path": location["path"],
                "line": location["line"],
                "source_uri": location["source_uri"],
                "base_signature": old["signature"] if old else None,
                "head_signature": new["signature"] if new else None,
                "base_location": base_location,
                "head_location": head_location,
            }
        )
    report["changes"] = changes
    return report


def compare(
    repo: str | Path,
    base: str,
    head: str,
    *,
    paths: Iterable[str | Path] | str | Path | None = None,
) -> dict[str, Any]:
    """Compare exported Python and Rust functions/classes, optionally by path."""
    return _compare(repo, base, head, paths=paths)


def compare_python(
    repo: str | Path,
    base: str,
    head: str,
    *,
    paths: Iterable[str | Path] | str | Path | None = None,
) -> dict[str, Any]:
    """Compare exported Python functions and class methods, optionally by path."""
    return _compare(repo, base, head, paths=paths, python_only=True)


def _link(location: dict[str, Any] | None) -> str:
    if not location:
        return "—"
    label = f"{location['path']}:{location['line']}"
    uri = location.get("source_uri")
    return f"[{label}]({uri})" if uri else label


def render_markdown(report: dict[str, Any]) -> str:
    """Render a comparison as a compact Chinese Markdown report."""
    if not report.get("available"):
        reason = str(report.get("reason") or "无法生成接口差异报告。")
        return f"# 公开接口差异报告\n\n{reason}\n"
    base = report["base"]
    head = report["head"]
    lines = [
        "# 公开接口差异报告",
        "",
        f"比较 `{base['ref']}`（`{base['commit'][:12]}`）与 `{head['ref']}`（`{head['commit'][:12]}`）",
        "",
        f"共发现 **{len(report['changes'])}** 项公开接口变化。",
        "",
        "| 变更 | 类型 | 符号 | 基准版本签名 | 目标版本签名 | 源码位置 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    if not report["changes"]:
        lines.append("| 无变化 | — | — | — | — | — |")
    for item in report["changes"]:
        symbol = f"{item['module']}.{item['name']}".replace("|", "\\|")
        old = (item.get("base_signature") or "—").replace("|", "\\|")
        new = (item.get("head_signature") or "—").replace("|", "\\|")
        if item["change"] == "删除":
            source = _link(item["base_location"])
        elif item["change"] == "新增":
            source = _link(item["head_location"])
        else:
            source = f"基准：{_link(item['base_location'])}<br>目标：{_link(item['head_location'])}"
        lines.append(
            f"| {item['change']} | {item['kind']} | `{symbol}` | `{old}` | `{new}` | {source} |"
        )
    lines.append("")
    return "\n".join(lines)


__all__ = ["compare", "compare_python", "render_markdown", "render_terminal"]
