"""Analyze module change activity alongside resolved dependency complexity."""

from __future__ import annotations

import re
import subprocess
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from atlas.module_graph import analyze as analyze_module_graph

from .render import render_markdown, render_terminal, render_text

_DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}\Z")


def _parse_date(value: str | None, option: str) -> date | None:
    if value is None:
        return None
    if not _DATE_PATTERN.fullmatch(value):
        raise ValueError(f"{option} 日期应使用 YYYY-MM-DD 格式。")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{option} 日期无效：{value}") from error


def _git(root: Path, *arguments: str) -> bytes:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *arguments],
            check=False,
            capture_output=True,
        )
    except OSError as error:
        raise ValueError(f"无法运行 Git：{error}") from error
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(detail or "Git 命令执行失败。")
    return result.stdout


def _has_commit(root: Path) -> bool:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--verify", "--quiet", "HEAD"],
            check=False,
            capture_output=True,
        )
    except OSError as error:
        raise ValueError(f"无法运行 Git：{error}") from error
    if result.returncode == 1:
        return False
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(detail or "Git 命令执行失败。")
    return True


def _commit_records(output: bytes) -> list[dict[str, Any]]:
    commits = []
    for record in output.split(b"\x1e"):
        if not record:
            continue
        header, separator, path_data = record.partition(b"\0")
        fields = header.strip(b"\n").split(b"\x1f", 1)
        if len(fields) != 2:
            continue
        commit_hash = fields[0].decode("ascii", errors="replace")
        try:
            timestamp = int(fields[1])
        except ValueError:
            continue
        paths = path_data.removeprefix(b"\n").split(b"\0") if separator else []
        commits.append(
            {
                "hash": commit_hash,
                "timestamp": timestamp,
                "files": [
                    path.decode("utf-8", errors="replace") for path in paths if path
                ],
            }
        )
    return commits


def _project_paths(git_paths: list[str], project_prefix: str) -> list[str]:
    project_files = []
    for git_path in git_paths:
        path = PurePosixPath(git_path)
        if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
            continue
        normalized = path.as_posix()
        if project_prefix:
            if normalized == project_prefix or not normalized.startswith(
                project_prefix + "/"
            ):
                continue
            normalized = normalized[len(project_prefix) + 1 :]
        if normalized:
            project_files.append(normalized)
    return project_files


def analyze(
    project: str | Path,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    """Rank indexed modules by Git commit activity and dependency complexity.

    Date limits are inclusive UTC calendar dates and use Git committer timestamps.
    Each module's risk score is commit frequency multiplied by its number of
    distinct incoming and outgoing dependency edges.
    """
    start_date = _parse_date(since, "--since")
    end_date = _parse_date(until, "--until")
    if start_date and end_date and start_date > end_date:
        raise ValueError("--since 不能晚于 --until。")

    root = Path(project).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"项目目录不存在：{root}")

    git_root = Path(
        _git(root, "rev-parse", "--show-toplevel").decode("utf-8").strip()
    ).resolve()
    try:
        project_prefix = root.relative_to(git_root).as_posix()
    except ValueError as error:
        raise ValueError(f"项目目录不在 Git 仓库中：{root}") from error
    if project_prefix == ".":
        project_prefix = ""

    commits = (
        _commit_records(
            _git(
                git_root,
                "log",
                "--format=%x1e%H%x1f%ct",
                "--name-only",
                "--no-renames",
                "-z",
                "--end-of-options",
            )
        )
        if _has_commit(git_root)
        else []
    )
    lower_timestamp = (
        int(datetime.combine(start_date, datetime.min.time(), timezone.utc).timestamp())
        if start_date
        else None
    )
    upper_timestamp = (
        int(datetime.combine(end_date, datetime.max.time(), timezone.utc).timestamp())
        if end_date
        else None
    )

    graph = analyze_module_graph(root)
    nodes = graph.get("nodes", [])
    nodes_by_id = {node["id"]: node for node in nodes}
    nodes_by_path = {
        PurePosixPath(str(node.get("path", ""))).as_posix(): node
        for node in nodes
        if node.get("path")
    }
    incoming: dict[str, set[str]] = defaultdict(set)
    outgoing: dict[str, set[str]] = defaultdict(set)
    for edge in graph.get("edges", []):
        source, target = edge.get("source"), edge.get("target")
        if source in nodes_by_id and target in nodes_by_id:
            outgoing[source].add(target)
            incoming[target].add(source)

    commits_by_module: dict[str, set[str]] = defaultdict(set)
    files_by_module: dict[str, set[str]] = defaultdict(set)
    qualifying_commits: set[str] = set()
    changed_files: set[str] = set()
    for commit in commits:
        timestamp = commit["timestamp"]
        if lower_timestamp is not None and timestamp < lower_timestamp:
            continue
        if upper_timestamp is not None and timestamp > upper_timestamp:
            continue
        project_files = _project_paths(commit["files"], project_prefix)
        if not project_files:
            continue
        matching_modules = {
            nodes_by_path[path]["id"] for path in project_files if path in nodes_by_path
        }
        if not matching_modules:
            continue
        qualifying_commits.add(commit["hash"])
        changed_files.update(path for path in project_files if path in nodes_by_path)
        for module_id in matching_modules:
            commits_by_module[module_id].add(commit["hash"])
            files_by_module[module_id].update(
                path
                for path in project_files
                if nodes_by_path.get(path, {}).get("id") == module_id
            )

    modules = []
    for node in nodes:
        module_id = node["id"]
        commit_frequency = len(commits_by_module[module_id])
        dependency_count = len(outgoing[module_id])
        dependent_count = len(incoming[module_id])
        dependency_complexity = dependency_count + dependent_count
        modules.append(
            {
                "id": module_id,
                "name": node.get("name", module_id),
                "path": node.get("path", ""),
                "commit_frequency": commit_frequency,
                "dependency_complexity": dependency_complexity,
                "dependency_count": dependency_count,
                "dependent_count": dependent_count,
                "risk_score": commit_frequency * dependency_complexity,
                "files": sorted(files_by_module[module_id]),
            }
        )
    modules.sort(
        key=lambda item: (
            -item["risk_score"],
            -item["commit_frequency"],
            -item["dependency_complexity"],
            str(item["id"]).casefold(),
        )
    )

    return {
        "project": str(root),
        "git_root": str(git_root),
        "since": since,
        "until": until,
        "commit_count": len(qualifying_commits),
        "changed_file_count": len(changed_files),
        "modules": modules,
        "empty_history": not qualifying_commits,
    }


__all__ = ["analyze", "render_markdown", "render_terminal", "render_text"]
