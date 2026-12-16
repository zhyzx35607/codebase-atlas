"""Map changed Git files to likely Python test files."""

from __future__ import annotations

import os
import subprocess
import tempfile
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Any

from atlas.change_impact import _index_revision, _normalize_file
from codebase_atlas import indexer
from codebase_atlas.review_risk import _resolve_revision

_SCHEMA = "codebase-atlas.changed-files-test-map.v1"
_TEST_DIRECTORIES = {"test", "tests", "testing"}
_STATUS_LABELS = {
    "A": "新增",
    "D": "删除",
    "M": "修改",
    "R": "重命名",
    "T": "类型变化",
    "U": "未合并",
    "?": "未跟踪",
}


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
    )
    if check and result.returncode:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(message or f"git {' '.join(arguments)} 执行失败")
    return result


def _repository_root(path: Path) -> Path:
    result = _git(path, "rev-parse", "--show-toplevel")
    return Path(os.fsdecode(result.stdout).strip()).resolve()


def _parse_name_status(output: bytes) -> list[dict[str, str]]:
    fields = output.decode("utf-8", errors="surrogateescape").split("\0")
    changed: list[dict[str, str]] = []
    cursor = 0
    while cursor < len(fields) and fields[cursor]:
        status = fields[cursor]
        if status[0] in {"R", "C"}:
            path = fields[cursor + 2]
            cursor += 3
        else:
            path = fields[cursor + 1]
            cursor += 2
        changed.append({"path": path, "status": status[0]})
    return changed


def _working_changes(repo: Path) -> list[dict[str, str]]:
    combined = _parse_name_status(
        _git(repo, "diff", "--no-renames", "--name-status", "-z", "HEAD", "--").stdout
    )
    staged = _parse_name_status(
        _git(
            repo,
            "diff",
            "--no-renames",
            "--cached",
            "--name-status",
            "-z",
            "HEAD",
            "--",
        ).stdout
    )
    unstaged = _parse_name_status(
        _git(repo, "diff", "--no-renames", "--name-status", "-z", "--").stdout
    )

    statuses: dict[str, str] = {}
    for entry in combined:
        statuses[entry["path"]] = entry["status"]
    for entries in (unstaged, staged):
        for entry in entries:
            statuses.setdefault(entry["path"], entry["status"])

    untracked = _git(repo, "ls-files", "--others", "--exclude-standard", "-z")
    for path in untracked.stdout.decode("utf-8", errors="surrogateescape").split("\0"):
        if path:
            statuses.setdefault(path, "?")
    return [
        {"path": path, "status": status} for path, status in sorted(statuses.items())
    ]


def _changed_paths(
    repo: Path, base_revision: str, head_revision: str
) -> list[dict[str, str]]:
    result = _git(
        repo,
        "diff",
        "--no-renames",
        "--name-status",
        "-z",
        base_revision,
        head_revision,
        "--",
    )
    return sorted(_parse_name_status(result.stdout), key=lambda item: item["path"])


def _is_test_path(path: str) -> bool:
    relative = PurePosixPath(path)
    filename = relative.name.lower()
    return (
        any(part.lower() in _TEST_DIRECTORIES for part in relative.parts[:-1])
        or filename.startswith("test")
        or filename.endswith(("_test.py", "_test.rs"))
    )


def _test_module_key(path: str) -> str:
    relative = PurePosixPath(path)
    parts = list(relative.with_suffix("").parts)
    for index, part in enumerate(parts[:-1]):
        if part.lower() in _TEST_DIRECTORIES:
            parts = parts[index + 1 :]
            break
    if parts and parts[0] == "src":
        parts.pop(0)
    if not parts:
        return ""
    filename = parts[-1]
    lowered = filename.lower()
    if lowered.startswith("test_"):
        filename = filename[5:]
    elif lowered.startswith("test") and len(filename) > 4:
        filename = filename[4:]
    elif lowered.endswith("_test"):
        filename = filename[:-5]
    parts[-1] = filename
    return ".".join(part.casefold() for part in parts if part)


def _source_module_keys(path: str) -> set[str]:
    relative = PurePosixPath(path)
    parts = list(relative.with_suffix("").parts)
    if parts and parts[0] == "src":
        parts.pop(0)
    if parts and parts[-1] == "__init__":
        parts.pop()
    dotted = ".".join(part.casefold() for part in parts if part)
    basename = relative.stem.casefold()
    return {key for key in (dotted, basename) if key}


def _import_matches_changed_module(
    import_record: dict[str, Any], changed_modules: set[str]
) -> bool:
    imported = str(import_record.get("module") or "").casefold()
    if not imported:
        return False
    names = {imported, imported.removeprefix("src.")}
    imported_name = import_record.get("name")
    if imported_name:
        names.update(f"{name}.{str(imported_name).casefold()}" for name in tuple(names))
    return bool(names & changed_modules)


def _module_maps(data: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    return (
        {module["path"]: module for module in data.get("modules", [])},
        {symbol["id"]: symbol for symbol in data.get("symbols", [])},
    )


def _test_matches(
    changed_path: str,
    target_data: dict[str, Any],
    indexed_data: Iterable[dict[str, Any]],
) -> list[dict[str, str]]:
    if PurePosixPath(changed_path).suffix.lower() != ".py":
        return []
    target_modules, _ = _module_maps(target_data)
    test_paths = {
        path for path in target_modules if _is_test_path(path) and path.endswith(".py")
    }
    reasons: dict[str, set[str]] = defaultdict(set)
    source_keys = _source_module_keys(changed_path)

    if changed_path in test_paths:
        reasons[changed_path].add("该变更文件本身是 Python 测试文件。")

    for data in indexed_data:
        modules_by_path, symbols_by_id = _module_maps(data)
        module_names = {
            module["path"]: str(module.get("name") or "")
            for module in data.get("modules", [])
        }
        changed_module = modules_by_path.get(changed_path)
        changed_module_names = set(source_keys)
        if changed_module:
            module_name = str(changed_module.get("name") or "").casefold()
            if module_name:
                changed_module_names.update(
                    {module_name, module_name.removeprefix("src.")}
                )

        for module in data.get("modules", []):
            test_path = str(module.get("path") or "")
            if test_path not in test_paths:
                continue
            test_keys = {
                _test_module_key(test_path),
                _test_module_key(PurePosixPath(test_path).name),
            }
            if test_keys & source_keys:
                reasons[test_path].add("测试文件名与变更模块名匹配。")
            if any(
                _import_matches_changed_module(item, changed_module_names)
                for item in module.get("imports", [])
            ):
                reasons[test_path].add("测试文件导入了变更模块。")

        for reference in data.get("references", []):
            target = symbols_by_id.get(reference.get("to"))
            source = symbols_by_id.get(reference.get("from"))
            if (
                reference.get("resolved")
                and target
                and target.get("path") == changed_path
            ):
                test_path = str(
                    (source or {}).get("path") or reference.get("path") or ""
                )
                if test_path in test_paths:
                    test_symbol = str(
                        (source or {}).get("qualname")
                        or (source or {}).get("name")
                        or "测试代码"
                    )
                    changed_symbol = str(
                        target.get("qualname") or target.get("name") or "变更符号"
                    )
                    reasons[test_path].add(
                        "静态索引发现测试符号 "
                        f"{test_symbol} 引用了变更符号 {changed_symbol}。"
                    )
            if source and source.get("path") in test_paths:
                module_name = module_names.get(source["path"], "").casefold()
                if module_name and module_name in changed_module_names:
                    reasons[source["path"]].add("测试模块与变更模块具有相同的模块名。")

    return [
        {"path": path, "reason": "；".join(sorted(reason_set))}
        for path, reason_set in sorted(reasons.items())
    ]


def analyze(
    repo: str | Path,
    *,
    working_tree: bool = False,
    base: str | None = None,
    head: str | None = None,
    files: Iterable[str | Path] | None = None,
) -> dict[str, Any]:
    """Find likely Python tests for changed files in Git or the worktree."""
    requested_repo = Path(repo).expanduser().resolve()
    if not requested_repo.is_dir():
        raise ValueError(f"仓库目录不存在：{requested_repo}")
    project = _repository_root(requested_repo)

    if working_tree:
        if base is not None or head is not None:
            raise ValueError("工作区模式不能同时指定 --base 或 --head")
        base_revision = _resolve_revision(project, "HEAD")
        head_revision = None
        changed = _working_changes(project)
        base_label, head_label = "HEAD", "工作区"
    else:
        if base is None or head is None:
            raise ValueError("比较提交时必须同时指定 base 和 head，或使用工作区模式")
        base_revision = _resolve_revision(project, base)
        head_revision = _resolve_revision(project, head)
        changed = _changed_paths(project, base_revision, head_revision)
        base_label, head_label = base, head

    if files:
        requested = {_normalize_file(project, value) for value in files}
        changed_paths = {item["path"] for item in changed}
        missing = sorted(requested - changed_paths)
        if missing:
            raise ValueError("指定文件没有出现在本次 Git 差异中：" + "、".join(missing))
        changed = [item for item in changed if item["path"] in requested]

    with tempfile.TemporaryDirectory(
        prefix="atlas-changed-files-test-map-", dir=os.environ.get("TMPDIR") or None
    ) as temporary:
        work = Path(temporary)
        baseline_data = _index_revision(project, base_revision, work / "base")
        if head_revision is None:
            target_data = indexer.index_project(project)
        else:
            target_data = _index_revision(project, head_revision, work / "head")

    current_modules, _ = _module_maps(target_data)
    baseline_modules, _ = _module_maps(baseline_data)
    indexed_data = (target_data, baseline_data)
    files_report: list[dict[str, Any]] = []
    for entry in changed:
        path = entry["path"]
        tests = _test_matches(path, target_data, indexed_data)
        record: dict[str, Any] = {
            "path": path,
            "status": entry["status"],
            "tests": tests,
        }
        if not tests:
            if PurePosixPath(path).suffix.lower() != ".py":
                record["reason"] = "暂不支持非 Python 文件的相关测试映射。"
            else:
                current_module = current_modules.get(path)
                baseline_module = baseline_modules.get(path)
                error_module = next(
                    (
                        module
                        for module in (current_module, baseline_module)
                        if module and module.get("error")
                    ),
                    None,
                )
                if error_module:
                    record["reason"] = (
                        "Python 文件解析失败，无法可靠查找相关测试："
                        f"{error_module['error']}"
                    )
                elif not current_module and not baseline_module:
                    record["reason"] = (
                        "该 Python 文件未进入静态索引，无法查找相关测试。"
                    )
                else:
                    record["reason"] = (
                        "未找到静态引用、导入或文件名匹配的 Python 测试。"
                    )
        files_report.append(record)

    return {
        "schema": _SCHEMA,
        "repo": str(project),
        "mode": "working-tree" if working_tree else "commits",
        "working_tree": working_tree,
        "base": base_label,
        "head": head_label,
        "base_revision": base_revision,
        "head_revision": head_revision,
        "files": files_report,
    }


def _code(value: Any) -> str:
    return chr(96) + str(value).replace(chr(96), "\\`") + chr(96)


def render_terminal(report: dict[str, Any]) -> str:
    """Render a concise Chinese summary for terminal output."""
    lines = [
        "变更文件测试地图",
        f"仓库：{report.get('repo', '')}",
        f"比较：{report.get('base', '')} → {report.get('head', '')}",
        f"变更文件：{len(report.get('files', []))}",
    ]
    files = report.get("files", [])
    if not files:
        lines.extend(["", "没有发现变更文件。"])
    for item in files:
        label = _STATUS_LABELS.get(item.get("status"), item.get("status", "变化"))
        lines.extend(["", f"[{label}] {item['path']}"])
        tests = item.get("tests", [])
        if tests:
            lines.append(f"相关测试：{len(tests)}")
            lines.extend(f"  - {test['path']}：{test['reason']}" for test in tests)
        else:
            lines.append(f"未找到相关测试：{item.get('reason', '无匹配结果。')}")
    return "\n".join(lines) + "\n"


def render_markdown(report: dict[str, Any]) -> str:
    """Render the test mapping as a Chinese Markdown report."""
    lines = [
        "# 变更文件测试地图",
        "",
        f"仓库：{_code(report.get('repo', ''))}",
        f"比较：{_code(report.get('base', ''))} → {_code(report.get('head', ''))}",
    ]
    files = report.get("files", [])
    if not files:
        lines.extend(["", "没有发现变更文件。"])
    else:
        lines.extend(["", "## 变更文件"])
        for item in files:
            label = _STATUS_LABELS.get(item.get("status"), item.get("status", "变化"))
            lines.extend(["", f"### {_code(item['path'])}（{label}）"])
            tests = item.get("tests", [])
            if tests:
                lines.append("相关测试：")
                lines.extend(
                    f"- {_code(test['path'])}：{test['reason']}" for test in tests
                )
            else:
                lines.append(f"未找到相关测试：{item.get('reason', '无匹配结果。')}")
    return "\n".join(lines) + "\n"


__all__ = ["analyze", "render_markdown", "render_terminal"]
