"""Git history and patches for a project file."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath
from typing import Any

from codebase_atlas.history import GitHistory, HistoryError


def _repository_prefix(history: GitHistory) -> str:
    if history.git_root is None:
        return ""
    try:
        prefix = history.project.relative_to(history.git_root).as_posix()
    except ValueError:
        return ""
    return "" if prefix == "." else prefix


def _project_path(repo_path: str, prefix: str) -> str | None:
    if not prefix:
        return repo_path
    try:
        return PurePosixPath(repo_path).relative_to(prefix).as_posix()
    except ValueError:
        return None


def _public_change(change: dict[str, str], prefix: str) -> dict[str, str]:
    """Keep rename status while expressing paths relative to the scanned project."""
    path = change["path"]
    result = {
        "status": change["status"],
        "path": _project_path(path, prefix) or path,
    }
    previous_path = change.get("previous_path")
    if previous_path is not None:
        result["previous_path"] = _project_path(previous_path, prefix) or previous_path
    return result


def _public_renames(changes: list[dict[str, str]], prefix: str) -> list[dict[str, str]]:
    return [
        {
            "from": public_change["previous_path"],
            "to": public_change["path"],
        }
        for public_change in (_public_change(change, prefix) for change in changes)
        if "previous_path" in public_change
    ]


def _public_files(files: list[str], prefix: str) -> list[str]:
    return [_project_path(path, prefix) or path for path in files]


def _patch_fields(patch: str) -> dict[str, Any]:
    return {
        "patch": patch,
        "additions": sum(
            line.startswith("+") and not line.startswith("+++")
            for line in patch.splitlines()
        ),
        "deletions": sum(
            line.startswith("-") and not line.startswith("---")
            for line in patch.splitlines()
        ),
    }


def _follow_changes(
    history: GitHistory, repo_path: str
) -> list[tuple[str, list[dict[str, str]]]]:
    """Read the file's complete rename-aware history in one Git invocation."""
    output = history._run(
        "log",
        "--follow",
        "--find-renames",
        "--name-status",
        "--format=%H",
        "-z",
        "--",
        f":(literal){repo_path}",
        timeout=60,
    )
    tokens = output.split("\x00")
    commits: list[tuple[str, list[dict[str, str]]]] = []
    commit_hash: str | None = None
    changes: list[dict[str, str]] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        candidate = token.strip()
        if re.fullmatch(r"[0-9a-f]{40,64}", candidate):
            if commit_hash is not None:
                commits.append((commit_hash, changes))
            commit_hash = candidate
            changes = []
            index += 1
            continue

        status = token.lstrip("\r\n")
        if not re.fullmatch(r"[ACDMRTUXB][0-9]*", status):
            index += 1
            continue
        index += 1
        if status.startswith(("R", "C")):
            if index + 1 >= len(tokens):
                break
            previous_path, path = tokens[index : index + 2]
            index += 2
            changes.append(
                {"status": status, "path": path, "previous_path": previous_path}
            )
        elif index < len(tokens):
            changes.append({"status": status, "path": tokens[index]})
            index += 1
    if commit_hash is not None:
        commits.append((commit_hash, changes))
    return commits


def _selected_file_commit(
    history: GitHistory, path: str, revision: str, prefix: str
) -> dict[str, Any]:
    project = str(history.project)
    try:
        full_hash = history._run(
            "rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}"
        ).strip()
        repo_path = history._path(path)
        tracked_path = repo_path
        selected_change: dict[str, str] | None = None
        for commit_hash, changes in _follow_changes(history, repo_path):
            change = next(
                (item for item in changes if item.get("path") == tracked_path), None
            )
            if commit_hash == full_hash and change is not None:
                selected_change = change
                break
            if change is not None and "previous_path" in change:
                tracked_path = change["previous_path"]

        if selected_change is None:
            return {
                "available": False,
                "reason": "指定提交不是此文件的变更记录。",
                "project": project,
                "path": path,
                "revision": revision,
            }

        patch_result = history.file_patch_by_repo_path(
            full_hash,
            tracked_path,
            previous_repo_path=selected_change.get("previous_path"),
        )
        if not patch_result.get("available"):
            return {
                **patch_result,
                "project": project,
                "path": path,
                "revision": revision,
            }

        metadata = history._records(
            history._run(
                "show",
                "-s",
                "--format=%H%x1f%h%x1f%s%x1f%an%x1f%aI",
                full_hash,
            )
        )
        if not metadata:
            return {
                "available": False,
                "reason": "无法读取指定提交的元信息。",
                "project": project,
                "path": path,
                "revision": revision,
            }
        change = _public_change(selected_change, prefix)
        commit = {
            **metadata[0],
            "path": path,
            "changes": [change],
            "files": [change["path"]],
            **_patch_fields(str(patch_result.get("patch", ""))),
        }
        if "previous_path" in selected_change:
            commit["renames"] = _public_renames([selected_change], prefix)
        return {
            "available": True,
            "project": project,
            "path": path,
            "revision": revision,
            "commit": commit,
            "change": change,
        }
    except (HistoryError, ValueError) as error:
        return {
            "available": False,
            "reason": str(error),
            "project": project,
            "path": path,
            "revision": revision,
        }


def analyze(
    repo: str | Path,
    path: str,
    *,
    limit: int = 20,
    commit: str | None = None,
) -> dict[str, Any]:
    """Return chronological metadata and patches for one project-relative file."""
    project = Path(repo).expanduser().resolve()
    history = GitHistory(project)
    result = history.file_history(path, limit=limit)
    if not result.get("available"):
        return {**result, "project": str(project)}

    prefix = _repository_prefix(history)
    try:
        tracked_path = history._path(path)
    except HistoryError as error:
        return {
            **result,
            "available": False,
            "reason": str(error),
            "project": str(project),
        }
    commits = []
    for entry in result["commits"]:
        patch = ""
        change = next(
            (
                item
                for item in entry.get("changes", [])
                if item.get("path") == tracked_path
            ),
            None,
        )
        if change is not None:
            patch_result = history.file_patch_by_repo_path(
                entry["hash"],
                tracked_path,
                previous_repo_path=change.get("previous_path"),
            )
            if patch_result.get("available"):
                patch = str(patch_result.get("patch", ""))

        public_changes = [_public_change(change, prefix)] if change is not None else []
        commit_entry = {
            **entry,
            "path": path,
            "changes": public_changes,
            "files": _public_files(entry.get("files", []), prefix),
            "renames": _public_renames(entry.get("changes", []), prefix),
            **_patch_fields(patch),
        }
        commits.append(commit_entry)
        if change is not None and "previous_path" in change:
            tracked_path = change["previous_path"]

    report = {**result, "project": str(project), "commits": commits}
    if commit is not None:
        selected = _selected_file_commit(history, path, commit, prefix)
        if selected.get("available"):
            report["selected_commit"] = selected["commit"]
        else:
            report["selected_commit"] = {
                "available": False,
                "reason": selected.get("reason", "无法读取指定提交。"),
                "revision": commit,
            }
    return report


def diff(repo: str | Path, path: str, revision: str) -> dict[str, Any]:
    """Return one file's diff and commit metadata for a requested revision."""
    project = Path(repo).expanduser().resolve()
    history = GitHistory(project)
    if not history.available:
        return {
            "available": False,
            "reason": history.reason,
            "project": str(project),
            "path": path,
        }
    prefix = _repository_prefix(history)
    selected = _selected_file_commit(history, path, revision, prefix)
    if not selected.get("available"):
        return selected
    return {
        "available": True,
        "project": str(project),
        "path": path,
        "commit": selected["commit"],
        "change": selected["change"],
    }


__all__ = ["analyze", "diff"]
