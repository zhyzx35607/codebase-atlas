"""统计 Git 文件变更频率并生成模块热点数据。"""

from __future__ import annotations

import subprocess
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from typing import Any


def _git_file_changes(
    repo: Path, revision_range: str
) -> tuple[int, Counter[str], dict[str, set[str]]]:
    """返回范围内提交数及每个仓库相对路径的变更次数。"""
    if not revision_range or revision_range.startswith("-"):
        raise ValueError("请提供有效的 Git 提交范围，例如 HEAD~10..HEAD。")

    try:
        result = subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "log",
                "--format=%x1e%H",
                "--name-only",
                "--no-renames",
                "-z",
                "--end-of-options",
                revision_range,
            ],
            check=False,
            capture_output=True,
        )
    except OSError as error:
        raise ValueError(f"无法运行 Git：{error}") from error
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(f"无法读取 Git 提交范围“{revision_range}”：{detail}")

    changes: Counter[str] = Counter()
    commits_by_path: dict[str, set[str]] = defaultdict(set)
    commit_count = 0
    for record in result.stdout.split(b"\x1e"):
        if not record:
            continue
        fields = record.split(b"\0")
        if not fields[0].strip():
            continue
        commit_count += 1
        commit_hash = fields[0].strip().decode("ascii", errors="replace")
        paths = fields[1:]
        if paths and paths[0].startswith(b"\n"):
            # git 在提交格式与第一条路径之间输出一个换行；其余路径不变。
            paths[0] = paths[0][1:]
        for raw_path in paths:
            if not raw_path:
                continue
            path = raw_path.decode("utf-8", errors="replace")
            changes[path] += 1
            commits_by_path[path].add(commit_hash)
    return commit_count, changes, commits_by_path


def analyze(repo: str | Path, revision_range: str) -> dict[str, Any]:
    """按提交范围统计文件和父目录模块的变更频率。

    每个提交中同一路径最多计一次；模块由文件的直接父目录定义，
    仓库根目录中的文件归入“根目录”。
    """
    project = Path(repo).expanduser().resolve()
    if not project.is_dir():
        raise ValueError(f"仓库目录不存在：{project}")

    try:
        root_result = subprocess.run(
            ["git", "-C", str(project), "rev-parse", "--show-toplevel"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError as error:
        raise ValueError(f"无法运行 Git：{error}") from error
    if root_result.returncode:
        raise ValueError(f"指定目录不是 Git 仓库：{project}")
    git_root = Path(root_result.stdout.strip()).resolve()
    commit_count, git_changes, git_commits_by_path = _git_file_changes(
        git_root, revision_range
    )
    project_changes: Counter[str] = Counter()
    project_commits_by_path: dict[str, set[str]] = defaultdict(set)
    for git_path, count in git_changes.items():
        path = PurePosixPath(git_path)
        if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
            continue
        relative_path = path.as_posix()
        project_changes[relative_path] += count
        project_commits_by_path[relative_path].update(git_commits_by_path[git_path])

    module_commits: dict[str, set[str]] = defaultdict(set)
    files = []
    modules: dict[str, dict[str, Any]] = {}
    for path, count in project_changes.items():
        parent = PurePosixPath(path).parent.as_posix()
        module_path = "" if parent == "." else parent
        module_name = "根目录" if not module_path else module_path
        source_file = git_root.joinpath(*PurePosixPath(path).parts)
        file_item = {
            "path": path,
            "changes": count,
            "commit_count": len(project_commits_by_path[path]),
            "module": module_name,
            "exists": source_file.is_file(),
        }
        files.append(file_item)
        module = modules.setdefault(
            module_path,
            {
                "path": module_path or ".",
                "name": module_name,
                "changes": 0,
                "file_count": 0,
                "commit_count": 0,
                "files": [],
            },
        )
        module["changes"] += count
        module["file_count"] += 1
        module["files"].append(path)
        module_commits[module_path].update(project_commits_by_path[path])

    files.sort(
        key=lambda item: (-item["changes"], item["path"].casefold(), item["path"])
    )
    module_rows = sorted(
        modules.values(),
        key=lambda item: (-item["changes"], item["path"].casefold(), item["path"]),
    )
    for item in module_rows:
        item["files"].sort(key=str.casefold)
        module_key = "" if item["path"] == "." else item["path"]
        item["commit_count"] = len(module_commits[module_key])

    return {
        "project": str(project),
        "git_root": str(git_root),
        "revision_range": revision_range,
        "commit_count": commit_count,
        "total_changes": sum(project_changes.values()),
        "files": files,
        "modules": module_rows,
    }


from .render import render_html

__all__ = ["analyze", "render_html"]
