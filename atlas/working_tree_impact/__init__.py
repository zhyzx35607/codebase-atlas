"""Analyze staged or unstaged Git changes against an existing Atlas index."""

from __future__ import annotations

import ast
import io
import os
import re
import subprocess
import tempfile
import tokenize
from functools import partial
from pathlib import Path, PurePosixPath
from typing import Any

from atlas.change_impact import _git_environment
from atlas.change_impact_query import analyze as analyze_change_impact
from codebase_atlas import indexer
from codebase_atlas.architecture.graph import build_graph
from codebase_atlas.indexer import _read_atlas_index, parse_module

__all__ = ["analyze", "render_checklist", "render_text"]

_HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_STATIC_LIMITATION = (
    "静态分析仅依据现有索引中可解析的定义和直接调用，可能遗漏反射、动态导入、"
    "运行时派发及其他动态关系；结果不等同于完整的运行时调用链。"
)
_UNTRACKED_LIMITATION = "Git diff 不包含未跟踪文件；请先将新文件加入 Git 索引后再分析。"
_STAGED_MODE = "staged_module_references"


def _git(
    repo: Path, *arguments: str, check: bool = True
) -> subprocess.CompletedProcess[bytes]:
    result = subprocess.run(
        [
            "git",
            "--literal-pathspecs",
            "--no-optional-locks",
            "-C",
            str(repo),
            *arguments,
        ],
        capture_output=True,
        check=False,
        env=_git_environment(),
    )
    if check and result.returncode:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(message or f"git {' '.join(arguments)} 执行失败")
    return result


def _repository_root(path: Path) -> Path:
    result = _git(path, "rev-parse", "--show-toplevel")
    return Path(os.fsdecode(result.stdout).strip()).resolve()


def _diff_arguments(scope: str) -> list[str]:
    arguments = ["diff", "--no-ext-diff", "--no-textconv", "--no-renames"]
    if scope == "staged":
        arguments.append("--cached")
    return arguments


def _changed_paths(repo: Path, scope: str) -> list[dict[str, str]]:
    result = _git(
        repo,
        *_diff_arguments(scope),
        "--name-status",
        "-z",
        "--",
    )
    fields = result.stdout.decode("utf-8", errors="surrogateescape").split("\0")
    changed: list[dict[str, str]] = []
    cursor = 0
    while cursor + 1 < len(fields) and fields[cursor]:
        status, path = fields[cursor], fields[cursor + 1]
        if path:
            changed.append({"status": status[:1], "path": path})
        cursor += 2
    return sorted(changed, key=lambda item: item["path"])


def _line_changes(repo: Path, scope: str, path: str) -> dict[str, Any]:
    result = _git(
        repo,
        *_diff_arguments(scope),
        "--no-color",
        "--unified=0",
        "--",
        path,
    )
    old_lines: set[int] = set()
    insertion_points: set[int] = set()
    added_lines = deleted_lines = 0
    has_hunk = False
    is_binary = False
    old_line = 0
    hunks = []
    old_count_value = 0
    for raw_line in result.stdout.splitlines():
        if raw_line.startswith((b"Binary files ", b"GIT binary patch")):
            is_binary = True
        match = _HUNK.match(raw_line)
        if match:
            old_start, old_count, new_start, new_count = match.groups()
            old_count_value = int(old_count or b"1")
            old_line = int(old_start) - (1 if old_count_value else 0)
            hunks.append(
                {
                    "old_start": int(old_start),
                    "old_count": int(old_count or b"1"),
                    "new_start": int(new_start),
                    "new_count": int(new_count or b"1"),
                }
            )
            if old_count_value == 0:
                insertion_points.add(int(old_start))
            has_hunk = True
            continue
        if not has_hunk or not raw_line or raw_line.startswith(b"\\"):
            continue
        if raw_line.startswith(b"-"):
            old_line += 1
            old_lines.add(old_line)
            deleted_lines += 1
        elif raw_line.startswith(b"+"):
            added_lines += 1
        elif raw_line.startswith(b" "):
            old_line += 1
    return {
        "old_lines": sorted(old_lines),
        "insertion_points": sorted(insertion_points),
        "added_lines": added_lines,
        "deleted_lines": deleted_lines,
        "has_hunk": has_hunk,
        "binary": is_binary,
        "hunks": hunks,
    }


def _normalize_path(value: str | Path) -> str:
    return str(value).replace("\\", "/").removeprefix("./")


def _index_symbols(data: dict[str, Any]) -> list[dict[str, Any]]:
    symbols = data.get("symbols")
    if isinstance(symbols, list) and symbols:
        return [symbol for symbol in symbols if isinstance(symbol, dict)]
    return [
        symbol
        for module in data.get("modules", [])
        if isinstance(module, dict)
        for symbol in module.get("symbols", [])
        if isinstance(symbol, dict)
    ]


def _line_number(value: Any, fallback: int = 1) -> int:
    try:
        return int(value or fallback)
    except (TypeError, ValueError):
        return fallback


def _symbols_for_lines(
    symbols: list[dict[str, Any]],
    path: str,
    old_lines: list[int],
    insertion_points: list[int],
) -> list[dict[str, Any]]:
    normalized = _normalize_path(path)
    matches: dict[str, dict[str, Any]] = {}
    anonymous = 0
    for symbol in symbols:
        if _normalize_path(str(symbol.get("path") or "")) != normalized:
            continue
        start = _line_number(symbol.get("start_lineno", symbol.get("lineno")))
        end = _line_number(symbol.get("end_lineno"), start)
        end = max(end, start)
        if not any(start <= line <= end for line in old_lines) and not any(
            start <= point < end for point in insertion_points
        ):
            continue
        identity = str(symbol.get("id") or "")
        if not identity:
            identity = (
                f"{symbol.get('qualname') or symbol.get('name')}:{start}:{anonymous}"
            )
            anonymous += 1
        matches[identity] = {**symbol, "_impact_start": start, "_impact_end": end}

    selected = list(matches.values())
    return [
        symbol
        for symbol in selected
        if not any(
            other is not symbol
            and symbol["_impact_start"] <= other["_impact_start"]
            and symbol["_impact_end"] >= other["_impact_end"]
            and (
                symbol["_impact_start"] < other["_impact_start"]
                or symbol["_impact_end"] > other["_impact_end"]
            )
            for other in selected
        )
    ]


def _symbol_name(symbol: dict[str, Any]) -> str:
    module = str(symbol.get("module") or "")
    qualname = str(symbol.get("qualname") or symbol.get("name") or "未知符号")
    return f"{module}.{qualname}" if module else qualname


def _read_selected_source(
    repo: Path, scope: str, path: str, cache: dict[str, str | None]
) -> str | None:
    if path in cache:
        return cache[path]
    relative = PurePosixPath(path)
    if relative.is_absolute() or ".." in relative.parts:
        cache[path] = None
        return None
    try:
        source_path = repo.joinpath(*relative.parts)
        if scope == "staged":
            output = _git(repo, "show", f":{path}", check=False)
            if output.returncode:
                cache[path] = None
                return None
            source = output.stdout.decode("utf-8", errors="replace")
        else:
            resolved = source_path.resolve(strict=True)
            if repo not in resolved.parents or not resolved.is_file():
                cache[path] = None
                return None
            source = resolved.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        source = None
    cache[path] = source
    return source


def _read_baseline_source(
    repo: Path, scope: str, path: str, cache: dict[str, str | None]
) -> str | None:
    if path in cache:
        return cache[path]
    revision = "HEAD" if scope == "staged" else f":{path}"
    reference = f"{revision}:{path}" if scope == "staged" else revision
    output = _git(repo, "show", reference, check=False)
    source = (
        output.stdout.decode("utf-8", errors="replace")
        if output.returncode == 0
        else None
    )
    cache[path] = source
    return source


def _definition_source(
    symbol: dict[str, Any],
    source: str | None,
    line_mapper: Any = None,
) -> str:
    if source is not None:
        lines = source.splitlines()
        start = _line_number(symbol.get("start_lineno", symbol.get("lineno")))
        end = _line_number(symbol.get("end_lineno"), start)
        if line_mapper is not None:
            mapped_start = line_mapper(start)
            if mapped_start is None:
                return ""
            mapped_lines = [
                mapped
                for old_line in range(start, max(start, end) + 1)
                if (mapped := line_mapper(old_line)) is not None
            ]
            if not mapped_lines:
                return ""
            start = mapped_start
            end = max(mapped_lines)
        if 1 <= start <= len(lines):
            return "\n".join(lines[start - 1 : max(start, end)])
        return ""
    return str(symbol.get("source") or "")


def _map_old_line(line: int, hunks: list[dict[str, int]]) -> int | None:
    offset = 0
    for hunk in hunks:
        old_start = hunk["old_start"]
        old_count = hunk["old_count"]
        new_start = hunk["new_start"]
        new_count = hunk["new_count"]
        if old_count == 0:
            if line <= old_start:
                return line + offset
            offset += new_count
            continue
        old_end = old_start + old_count - 1
        if line < old_start:
            return line + offset
        if line <= old_end:
            if new_count == 0:
                return None
            return new_start + min(line - old_start, new_count - 1)
        offset += new_count - old_count
    return line + offset


def _target_symbol(
    symbol: dict[str, Any],
    path: str,
    source: str | None,
    cache: dict[str, list[dict[str, Any]] | None],
) -> dict[str, Any] | None:
    if source is None:
        return None
    normalized = _normalize_path(path)
    if normalized not in cache:
        module_name = str(symbol.get("module") or "")
        module = parse_module(Path(normalized), module_name, source.encode("utf-8"))
        cache[normalized] = module.get("symbols") if not module.get("error") else None
    target_symbols = cache[normalized]
    if target_symbols is None:
        return None
    qualname = symbol.get("qualname")
    kind = symbol.get("kind")
    matches = [
        candidate
        for candidate in target_symbols
        if candidate.get("qualname") == qualname and candidate.get("kind") == kind
    ]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        return None

    indexed_line = _line_number(symbol.get("lineno"))
    nearest_distance = min(
        abs(_line_number(candidate.get("lineno")) - indexed_line)
        for candidate in matches
    )
    nearest = [
        candidate
        for candidate in matches
        if abs(_line_number(candidate.get("lineno")) - indexed_line) == nearest_distance
    ]
    return nearest[0] if len(nearest) == 1 else None


def _direct_callers(
    repo: Path,
    scope: str,
    symbol: dict[str, Any],
    index_path: Path,
    baseline_source_cache: dict[str, str | None],
) -> tuple[list[dict[str, Any]], str | None]:
    symbol_id = symbol.get("id")
    if not symbol_id:
        return [], "索引符号缺少 ID，无法查询直接调用方。"
    try:
        impact = analyze_change_impact(
            repo, symbol_query=str(symbol_id), index_path=index_path
        )
    except (OSError, TypeError, ValueError) as error:
        return [], f"无法查询静态调用方：{error}"
    callers = []
    for caller in impact.get("callers", []):
        path = str(caller.get("path") or "")
        line = _line_number(caller.get("line"))
        source = _read_baseline_source(repo, scope, path, baseline_source_cache)
        full_line = ""
        if source is not None:
            source_lines = source.splitlines()
            if 1 <= line <= len(source_lines):
                full_line = source_lines[line - 1].strip()
        callers.append(
            {
                **caller,
                "source": full_line or str(caller.get("source") or ""),
                "call_source": str(caller.get("source") or ""),
            }
        )
    return callers, None


def _file_reason(
    path: str,
    change: dict[str, Any],
    index_error: str | None,
    modules_by_path: dict[str, dict[str, Any]],
) -> str | None:
    if Path(path).suffix != ".py":
        return "仅支持 Python 文件的符号和调用关系分析。"
    if change["binary"]:
        return "二进制文件没有可映射的文本差异块。"
    if not change["has_hunk"]:
        return "Git 未提供文本差异块（可能是仅文件模式变化）。"
    if index_error:
        return f"Atlas 索引不可用：{index_error}"
    module = modules_by_path.get(_normalize_path(path))
    if module is None:
        return "该文件未出现在现有 Atlas 索引中，无法映射符号。"
    if module.get("error"):
        return f"索引中的 Python 文件解析失败：{module['error']}"
    return None


def _staged_paths(repo: Path, head: str | None) -> list[dict[str, Any]]:
    arguments = [
        "diff",
        "--cached",
        "--no-ext-diff",
        "--no-textconv",
        "--find-renames",
        "--no-relative",
        "--name-status",
        "-z",
    ]
    if head:
        arguments.append(head)
    fields = _git(repo, *arguments, "--").stdout.split(b"\0")
    changed = []
    cursor = 0
    while cursor < len(fields) and fields[cursor]:
        status = fields[cursor].decode("ascii")[:1]
        cursor += 1
        old_path = None
        if status in {"R", "C"}:
            old_path = os.fsdecode(fields[cursor])
            cursor += 1
        path = os.fsdecode(fields[cursor])
        cursor += 1
        changed.append({"path": path, "status": status, "old_path": old_path})
    return sorted(changed, key=lambda item: item["path"])


def _staged_entries(repo: Path) -> dict[str, list[tuple[str, str, int]]]:
    entries: dict[str, list[tuple[str, str, int]]] = {}
    for entry in _git(repo, "ls-files", "--stage", "-z").stdout.split(b"\0"):
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        mode, object_id, stage = metadata.split()
        entries.setdefault(os.fsdecode(raw_path), []).append(
            (mode.decode("ascii"), object_id.decode("ascii"), int(stage))
        )
    return entries


def _head_entries(repo: Path, head: str) -> dict[str, list[tuple[str, str, int]]]:
    entries: dict[str, list[tuple[str, str, int]]] = {}
    tree = _git(repo, "ls-tree", "-r", "-z", "--full-tree", head).stdout
    for entry in tree.split(b"\0"):
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        mode, _, object_id = metadata.split()
        entries[os.fsdecode(raw_path)] = [
            (mode.decode("ascii"), object_id.decode("ascii"), 0)
        ]
    return entries


def _snapshot_candidates(
    entries: dict[str, list[tuple[str, str, int]]],
) -> tuple[dict[str, str], dict[str, str]]:
    sources = {}
    skipped = {}
    for path, versions in entries.items():
        relative = PurePosixPath(path)
        if relative.is_absolute() or ".." in relative.parts:
            skipped[path] = "Git 路径无法安全映射到临时源码快照。"
        elif any(stage != 0 for _, _, stage in versions):
            skipped[path] = (
                "该文件存在未解决的合并阶段，暂存区缺少唯一的 stage 0 内容。"
            )
        elif versions[0][0] == "120000":
            skipped[path] = "该暂存文件是符号链接，当前模块分析仅解析普通源码文件。"
        elif versions[0][0] == "160000":
            skipped[path] = "该暂存条目是 Git 子模块，当前模块分析仅覆盖本仓库源码。"
        elif versions[0][0] not in {"100644", "100755"}:
            skipped[path] = "该 Git 文件模式尚未纳入源码快照分析。"
        elif any(
            part in indexer.SKIP_DIRECTORIES or part == ".atlas"
            for part in relative.parts[:-1]
        ):
            skipped[path] = "该文件位于 Atlas 跳过的目录中，当前模块分析未覆盖此路径。"
        elif relative.suffix not in {".py", ".rs"}:
            skipped[path] = "当前模块分析仅支持 Python（.py）和 Rust（.rs）源码文件。"
        else:
            sources[path] = versions[0][1]
    return sources, skipped


def _snapshot_blobs(
    repo: Path, object_ids: set[str]
) -> tuple[dict[str, bytes], dict[str, str]]:
    if not object_ids:
        return {}, {}
    ordered = sorted(object_ids)
    batch = subprocess.run(
        [
            "git",
            "--no-optional-locks",
            "-C",
            str(repo),
            "cat-file",
            "--batch",
        ],
        input="".join(f"{object_id}\n" for object_id in ordered).encode("ascii"),
        capture_output=True,
        check=False,
        env=_git_environment(),
    )
    if batch.returncode:
        message = batch.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(message or "读取已捕获的 Git 源码对象失败")
    blobs = {}
    missing = {}
    cursor = 0
    for object_id in ordered:
        header_end = batch.stdout.find(b"\n", cursor)
        if header_end < 0:
            raise ValueError("Git 源码对象响应缺少完整的对象头")
        header = batch.stdout[cursor:header_end].split()
        cursor = header_end + 1
        if len(header) == 2 and header[1] == b"missing":
            missing[object_id] = "已捕获的源码对象在本地 Git 对象库中不可用。"
            continue
        if (
            len(header) != 3
            or header[0].decode("ascii") != object_id
            or header[1] != b"blob"
        ):
            raise ValueError(f"Git 源码对象响应无效：{object_id}")
        size = int(header[2])
        end = cursor + size
        if end >= len(batch.stdout) or batch.stdout[end : end + 1] != b"\n":
            raise ValueError(f"Git 源码对象内容不完整：{object_id}")
        blobs[object_id] = batch.stdout[cursor:end]
        cursor = end + 1
    return blobs, missing


def _index_snapshot(
    destination: Path, sources: dict[str, str], blobs: dict[str, bytes]
) -> dict[str, Any]:
    destination.mkdir(parents=True)
    for path, object_id in sources.items():
        if object_id not in blobs:
            continue
        target = destination.joinpath(*PurePosixPath(path).parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(blobs[object_id])
    (destination / ".git").mkdir()
    return indexer.index_project(destination)


def _import_key(imported: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(
        imported.get(key) for key in ("line", "statement", "module", "name", "alias")
    )


def _python_import_sources(
    module: dict[str, Any], contents: bytes
) -> dict[tuple[Any, ...], list[dict[str, Any]]]:
    encoding, _ = tokenize.detect_encoding(io.BytesIO(contents).readline)
    source = contents.decode(encoding)
    tree = ast.parse(source, filename=module["path"])
    package = (
        module["name"]
        if PurePosixPath(module["path"]).name == "__init__.py"
        else module["name"].rpartition(".")[0]
    )
    statements: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        collector = indexer._ImportCollector(package)
        collector.visit(node)
        evidence = {
            "line": node.lineno,
            "end_line": node.end_lineno or node.lineno,
            "statement": ast.get_source_segment(source, node) or "",
        }
        for imported in collector.imports:
            statements.setdefault(_import_key(imported), []).append(evidence)
    return statements


def _staged_imports(
    data: dict[str, Any], sources: dict[str, str], blobs: dict[str, bytes]
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    evidence = []
    for module in data.get("modules", []):
        if module.get("error"):
            continue
        contents = blobs[sources[module["path"]]]
        if module.get("language") == "rust":
            source = contents.decode("utf-8")
            statements: dict[int, dict[str, Any]] = {}
            pattern = re.compile(r"(?m)^\s*(?:pub(?:\([^)]*\))?\s+)?use\s+([^;]+);")
            for match in pattern.finditer(source):
                parser_line = source.count("\n", 0, match.start()) + 1
                start = match.start() + len(match.group()) - len(match.group().lstrip())
                statements[parser_line] = {
                    "line": source.count("\n", 0, start) + 1,
                    "end_line": source.count("\n", 0, match.end()) + 1,
                    "statement": source[start : match.end()],
                }
            for imported in module.get("imports", []):
                statement = statements.get(imported["line"])
                if statement:
                    evidence.append(
                        (
                            imported,
                            {
                                "module": module["id"],
                                "path": module["path"],
                                **statement,
                            },
                        )
                    )
        else:
            python_statements = _python_import_sources(module, contents)
            for imported in module.get("imports", []):
                for statement in python_statements.get(_import_key(imported), []):
                    evidence.append(
                        (
                            imported,
                            {
                                "module": module["id"],
                                "path": module["path"],
                                **statement,
                            },
                        )
                    )
    return evidence


def _module_references(
    module: str | None,
    previous_module: str | None,
    imports: list[tuple[dict[str, Any], dict[str, Any]]],
    import_edges: set[tuple[str, str]],
) -> list[dict[str, Any]]:
    references: dict[tuple[Any, ...], dict[str, Any]] = {}
    for imported, evidence in imports:
        target = None
        basis = "index"
        if (
            module
            and imported.get("resolved")
            and imported.get("target") == module
            and (evidence["module"], module) in import_edges
        ):
            target = module
        elif previous_module and evidence["module"] != previous_module:
            base = imported.get("module") or ""
            name = imported.get("name")
            candidate = f"{base}.{name}" if base and name else name or base
            if previous_module in {base, candidate}:
                target = previous_module
                basis = "head_identity"
        if target is None:
            continue
        reference = {**evidence, "target": target, "basis": basis}
        key = tuple(reference.values())
        references[key] = reference
    return sorted(
        references.values(),
        key=lambda item: (
            item["path"],
            item["line"],
            item["end_line"],
            item["statement"],
            item["target"],
        ),
    )


def _analyze_staged_default(project: Path) -> dict[str, Any]:
    head_result = _git(
        project,
        "rev-parse",
        "--verify",
        "--end-of-options",
        "HEAD^{commit}",
        check=False,
    )
    head = (
        head_result.stdout.decode("ascii").strip()
        if not head_result.returncode
        else None
    )
    changed = _staged_paths(project, head)
    report: dict[str, Any] = {
        "project": str(project),
        "scope": "staged",
        "index_path": None,
        "mode": _STAGED_MODE,
        "analysis_scope": _STAGED_MODE,
        "changed_files": [],
        "limitations": [
            (
                "分析依据已捕获 Git index 中可静态解析的直接模块 import/use 关系，"
                "可能遗漏动态导入、运行时派发和间接引用。"
            ),
            "外部依赖及无法解析到仓库模块的导入未纳入普通模块引用关系。",
        ],
    }
    if not changed:
        return report
    entries = _staged_entries(project)
    sources, skipped = _snapshot_candidates(entries)
    needs_head = any(item["status"] in {"D", "R", "C"} for item in changed)
    old_sources, old_skipped = _snapshot_candidates(
        _head_entries(project, head) if needs_head and head else {}
    )
    blobs, missing = _snapshot_blobs(
        project, set(sources.values()) | set(old_sources.values())
    )
    for path, object_id in sources.items():
        if object_id in missing:
            skipped[path] = missing[object_id]
    for path, object_id in old_sources.items():
        if object_id in missing:
            old_skipped[path] = missing[object_id]
    with tempfile.TemporaryDirectory(prefix="atlas-staged-review-") as temporary:
        root = Path(temporary)
        data = _index_snapshot(root / "index" / project.name, sources, blobs)
        graph = build_graph(data)
        old_data = (
            _index_snapshot(root / "head" / project.name, old_sources, blobs)
            if needs_head and head
            else {"modules": []}
        )
    modules = {module["path"]: module for module in data.get("modules", [])}
    previous_modules = {
        module["path"]: module for module in old_data.get("modules", [])
    }
    imports = _staged_imports(data, sources, blobs)
    import_edges = {
        (edge["source"], edge["target"])
        for edge in graph.get("edges", [])
        if "import" in edge.get("kinds", [])
    }
    failed_sources = sorted(
        set(skipped).intersection(sources)
        | {path for path, module in modules.items() if module.get("error")}
    )
    if failed_sources:
        report["limitations"].append(
            "部分暂存源码无法解析，引用范围受限。相关文件为 "
            + "、".join(failed_sources)
            + "。"
        )
    for item in changed:
        path = item["path"]
        status = item["status"]
        old_path = item.get("old_path") or (path if status == "D" else None)
        current = modules.get(path)
        previous = previous_modules.get(old_path) if old_path else None
        module = current["id"] if current else None
        previous_module = previous["id"] if previous else None
        reasons = []
        if status == "D":
            scope = "依据 HEAD 原模块身份，检查暂存源码中保留的直接导入。"
            reasons.append("文件已暂存删除，分析限于 HEAD 原模块身份匹配的暂存导入。")
        elif status in {"R", "C"}:
            scope = "检查暂存新模块的直接引用，并匹配 HEAD 原模块身份的暂存导入。"
            reasons.append("文件路径已变化，分析限于暂存新模块及 HEAD 原模块身份。")
        else:
            scope = "检查 Git index 快照中可静态解析的直接模块引用。"
        if status != "D":
            if path in skipped:
                reasons.append(skipped[path])
            elif current is None:
                reasons.append("该文件无法映射到捕获的暂存源码模块。")
            elif current.get("error"):
                reasons.append(f"暂存源码解析失败，原因是 {current['error']}。")
        if old_path:
            if old_path in old_skipped:
                reasons.append(old_skipped[old_path])
            elif previous is None:
                reasons.append("HEAD 中的原路径无法解析为受支持的模块身份。")
            elif previous.get("error"):
                reasons.append("HEAD 原模块源码解析受限，仅使用其路径模块身份。")
        if failed_sources and module and not current.get("error"):
            reasons.append("部分暂存源码无法解析，潜在直接引用方的覆盖范围受限。")
        report["changed_files"].append(
            {
                **item,
                "module": module,
                "previous_module": previous_module,
                "analysis_scope": scope,
                "analysis_complete": not reasons,
                "reason": " ".join(reasons) or None,
                "references": _module_references(
                    module, previous_module, imports, import_edges
                ),
            }
        )
    return report


def analyze(
    repo: str | Path,
    *,
    scope: str,
    index_path: str | Path | None = None,
) -> dict[str, Any]:
    """Analyze Git's staged or unstaged tracked-file diff without changing state."""
    if scope not in {"staged", "unstaged"}:
        raise ValueError("改动范围必须是 staged 或 unstaged")
    requested_repo = Path(repo).expanduser().resolve()
    if not requested_repo.is_dir():
        raise ValueError(f"仓库目录不存在：{requested_repo}")
    project = _repository_root(requested_repo)
    if scope == "staged" and index_path is None:
        return _analyze_staged_default(project)
    changed = _changed_paths(project, scope)
    atlas_path = (
        Path(index_path).expanduser() if index_path is not None else project / ".atlas"
    )
    base_report: dict[str, Any] = {
        "project": str(project),
        "scope": scope,
        "index_path": str(atlas_path),
        "changed_files": [],
        "limitations": [_STATIC_LIMITATION, _UNTRACKED_LIMITATION],
    }
    if not changed:
        return base_report

    index_error = None
    data: dict[str, Any] = {}
    try:
        _, _, data = _read_atlas_index(atlas_path)
    except (OSError, TypeError, ValueError) as error:
        index_error = str(error)
    modules_by_path = {
        _normalize_path(str(module.get("path") or "")): module
        for module in data.get("modules", [])
        if isinstance(module, dict) and module.get("path")
    }
    symbols = _index_symbols(data) if not index_error else []
    source_cache: dict[str, str | None] = {}
    baseline_source_cache: dict[str, str | None] = {}
    target_symbols_cache: dict[str, list[dict[str, Any]] | None] = {}
    file_reports = []

    for item in changed:
        path = item["path"]
        change = _line_changes(project, scope, path)
        reason = _file_reason(path, change, index_error, modules_by_path)
        touched = (
            _symbols_for_lines(
                symbols,
                path,
                change["old_lines"],
                change["insertion_points"],
            )
            if reason is None
            else []
        )
        if reason is None and not touched:
            reason = "差异行无法映射到现有索引中的符号范围。"
        selected_source = _read_selected_source(project, scope, path, source_cache)
        baseline_source = _read_baseline_source(
            project, scope, path, baseline_source_cache
        )
        file_record: dict[str, Any] = {
            "path": path,
            "status": item["status"],
            "added_lines": change["added_lines"],
            "deleted_lines": change["deleted_lines"],
            "binary": change["binary"],
            "has_hunk": change["has_hunk"],
            "reason": reason,
            "symbols": [],
        }
        for symbol in sorted(
            touched,
            key=lambda item: (
                _line_number(item.get("lineno")),
                _symbol_name(item),
            ),
        ):
            callers, caller_error = _direct_callers(
                project, scope, symbol, atlas_path, baseline_source_cache
            )
            indexed_line = _line_number(symbol.get("lineno"))
            indexed_start = _line_number(
                symbol.get("start_lineno", symbol.get("lineno"))
            )

            line_mapper = partial(_map_old_line, hunks=change["hunks"])

            target_line = line_mapper(indexed_line)
            target_start = line_mapper(indexed_start)
            target_symbol = (
                _target_symbol(symbol, path, selected_source, target_symbols_cache)
                if selected_source is not None and item["status"] != "D"
                else None
            )
            symbol_deleted = (
                item["status"] == "D"
                or target_start is None
                or target_line is None
                or (
                    selected_source is not None
                    and target_symbols_cache.get(_normalize_path(path)) is not None
                    and target_symbol is None
                )
            )
            use_target_source = (
                not symbol_deleted
                and selected_source is not None
                and target_symbol is not None
            )
            if use_target_source:
                target_line = _line_number(target_symbol.get("lineno"))
            definition_line = (
                target_line
                if use_target_source and target_line is not None
                else indexed_line
            )
            definition = _definition_source(
                target_symbol if use_target_source else symbol,
                selected_source if use_target_source else baseline_source,
            )
            symbol_record = {
                "id": str(symbol.get("id") or ""),
                "name": _symbol_name(symbol),
                "kind": str(symbol.get("kind") or "symbol"),
                "path": path,
                "line": definition_line,
                "change": "deleted" if symbol_deleted else "modified",
                "source": definition,
                "callers": callers,
            }
            if caller_error:
                symbol_record["caller_error"] = caller_error
            file_record["symbols"].append(symbol_record)
        file_reports.append(file_record)

    base_report["changed_files"] = file_reports
    return base_report


def _scope_label(scope: str) -> str:
    return (
        "暂存区（HEAD → Git index）"
        if scope == "staged"
        else "未暂存工作区（Git index → 工作区）"
    )


def _render_staged_text(report: dict[str, Any]) -> str:
    changed = report.get("changed_files", [])
    if not changed:
        return "没有发现暂存文件。\n"
    lines = ["暂存文件审查导航", f"暂存文件（{len(changed)}）"]
    for item in changed:
        path = item["path"]
        if item.get("old_path"):
            path = f"{item['old_path']} → {path}"
        lines.append(f"- {path}（{item['status']}）")
        if item.get("module"):
            lines.append(f"  模块 {item['module']}")
        if item.get("previous_module"):
            lines.append(f"  HEAD 原模块 {item['previous_module']}")
        lines.append(f"  分析范围 {item['analysis_scope']}")
        if item.get("reason"):
            lines.append(f"  分析受限 {item['reason']}")
        references = item.get("references", [])
        lines.append(f"  直接引用模块（静态，{len(references)}）")
        for reference in references:
            lines.append(
                f"    {reference['module']}（{reference['path']}:{reference['line']}）"
            )
            if reference["basis"] == "head_identity":
                lines.append("      依据 HEAD 原模块身份匹配暂存导入。")
            lines.extend(
                f"      {line}" for line in reference["statement"].splitlines()
            )
        if not references:
            lines.append("    在上述范围内未发现可静态解析的直接模块引用。")
    lines.append("分析限制")
    lines.extend(f"- {limitation}" for limitation in report.get("limitations", []))
    return "\n".join(lines) + "\n"


def render_text(report: dict[str, Any]) -> str:
    """Render working-tree impact as a terminal-friendly report."""
    if report.get("mode") == _STAGED_MODE:
        return _render_staged_text(report)
    changed_files = report.get("changed_files", [])
    if not changed_files:
        return "没有发现差异文件。\n"
    lines = [f"工作区改动影响：{_scope_label(str(report.get('scope') or ''))}"]
    lines.append(f"差异文件（{len(changed_files)}）")
    for item in changed_files:
        lines.append(
            f"- {item['path']}（{item['status']}；新增 {item['added_lines']} 行，"
            f"删除 {item['deleted_lines']} 行）"
        )
        if item.get("reason"):
            lines.append(f"  未映射：{item['reason']}")
        for symbol in item.get("symbols", []):
            action = "已删除" if symbol.get("change") == "deleted" else "已修改"
            lines.append(
                f"  定义：{symbol['name']}（{symbol['path']}:{symbol['line']}；{action}）"
            )
            if symbol.get("source"):
                lines.extend(f"    {line}" for line in symbol["source"].splitlines())
            callers = symbol.get("callers", [])
            lines.append(f"  直接调用方（静态，{len(callers)}）")
            for caller in callers:
                lines.append(
                    f"    {caller.get('caller', '未知调用方')}（"
                    f"{caller.get('path', '')}:{caller.get('line', 1)}）"
                )
                if caller.get("call_source"):
                    lines.append(f"      调用：{caller['call_source']}")
                if caller.get("source"):
                    lines.append(f"      源码：{caller['source']}")
            if symbol.get("caller_error"):
                lines.append(f"    调用方查询未完成：{symbol['caller_error']}")
            if not callers:
                lines.append("    未发现索引中可静态解析的直接调用方。")
        if not item.get("symbols") and not item.get("reason"):
            lines.append("  未发现可映射的定义或调用关系。")
    lines.append(f"限制：{'; '.join(report.get('limitations', []))}")
    return "\n".join(lines) + "\n"


def _fence(source: str) -> str:
    longest = max(
        (len(match.group()) for match in re.finditer(r"`+", source)), default=0
    )
    return "`" * max(3, longest + 1)


def _render_staged_checklist(report: dict[str, Any]) -> str:
    lines = ["# 暂存文件审查导航", ""]
    changed = report.get("changed_files", [])
    if not changed:
        return "\n".join([*lines, "没有发现暂存文件。", ""])
    for item in changed:
        path = item["path"]
        if item.get("old_path"):
            path = f"{item['old_path']} → {path}"
        heading = f"## [ ] `{path}`（{item['status']}）"
        if item.get("reason"):
            heading += f" {item['reason']}"
        lines.extend([heading, ""])
        if item.get("module"):
            lines.extend([f"模块 `{item['module']}`", ""])
        if item.get("previous_module"):
            lines.extend([f"HEAD 原模块 `{item['previous_module']}`", ""])
        lines.extend([f"分析范围 {item['analysis_scope']}", ""])
        references = item.get("references", [])
        lines.extend([f"### 直接引用模块（静态，{len(references)}）", ""])
        for reference in references:
            lines.extend(
                [
                    (
                        f"- [ ] `{reference['module']}`"
                        f"（`{reference['path']}:{reference['line']}`）"
                    ),
                    "",
                ]
            )
            if reference["basis"] == "head_identity":
                lines.extend(["依据 HEAD 原模块身份匹配暂存导入。", ""])
            fence = _fence(reference["statement"])
            language = "rust" if reference["path"].endswith(".rs") else "python"
            lines.extend([f"{fence}{language}", reference["statement"], fence, ""])
        if not references:
            lines.extend(["在上述范围内未发现可静态解析的直接模块引用。", ""])
    lines.extend(
        ["## 分析限制", "", *[f"- {item}" for item in report.get("limitations", [])]]
    )
    return "\n".join(lines).rstrip() + "\n"


def render_checklist(report: dict[str, Any]) -> str:
    """Render a Markdown checklist for reviewing detected changes."""
    if report.get("mode") == _STAGED_MODE:
        return _render_staged_checklist(report)
    changed_files = report.get("changed_files", [])
    lines = ["# 工作区改动影响检查清单", ""]
    if not changed_files:
        lines.append("- 没有发现差异文件。")
        return "\n".join(lines) + "\n"
    lines.extend([f"范围：{_scope_label(str(report.get('scope') or ''))}", ""])
    for item in changed_files:
        lines.append(
            f"## [ ] `{item['path']}`（{item['status']}；新增 {item['added_lines']} 行，"
            f"删除 {item['deleted_lines']} 行）"
        )
        if item.get("reason"):
            lines.extend(["", f"- 未映射：{item['reason']}"])
        for symbol in item.get("symbols", []):
            action = "已删除" if symbol.get("change") == "deleted" else "已修改"
            lines.extend(
                [
                    "",
                    f"- 定义：`{symbol['name']}`（`{symbol['path']}:{symbol['line']}`；{action}）",
                ]
            )
            if symbol.get("source"):
                fence = _fence(symbol["source"])
                lines.extend(["", f"{fence}python", symbol["source"], fence])
            callers = symbol.get("callers", [])
            lines.extend(["", f"- 直接调用方（静态，{len(callers)}）"])
            for caller in callers:
                lines.append(
                    f"  - `{caller.get('caller', '未知调用方')}`（"
                    f"`{caller.get('path', '')}:{caller.get('line', 1)}`）"
                )
                if caller.get("call_source"):
                    lines.append(f"    - 调用：`{caller['call_source']}`")
                if caller.get("source"):
                    lines.append(f"    - 源码：`{caller['source']}`")
            if symbol.get("caller_error"):
                lines.append(f"  - 调用方查询未完成：{symbol['caller_error']}")
            if not callers:
                lines.append("  - 未发现索引中可静态解析的直接调用方。")
        if not item.get("symbols") and not item.get("reason"):
            lines.extend(["", "- 未发现可映射的定义或调用关系。"])
        lines.append("")
    lines.extend(
        ["## 限制", "", *[f"- {item}" for item in report.get("limitations", [])]]
    )
    return "\n".join(lines).rstrip() + "\n"
