"""Git history and patches for a project file."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Any

from codebase_atlas.history import GitHistory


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


def analyze(repo: str | Path, path: str, *, limit: int = 20) -> dict[str, Any]:
    """Return chronological metadata and patches for one project-relative file."""
    project = Path(repo).expanduser().resolve()
    history = GitHistory(project)
    result = history.file_history(path, limit=limit)
    if not result.get("available"):
        return {**result, "project": str(project)}

    prefix = _repository_prefix(history)
    relative_path = PurePosixPath(path.replace("\\", "/")).as_posix()
    tracked_path = f"{prefix}/{relative_path}" if prefix else relative_path
    commits = []
    for entry in result["commits"]:
        patch = ""
        renames = entry.get("renames", [])
        previous_path = next(
            (
                str(rename["from"])
                for rename in renames
                if rename.get("to") == tracked_path
            ),
            None,
        )
        if tracked_path in entry.get("files", []):
            project_path = _project_path(tracked_path, prefix)
            if project_path is not None:
                patch_result = history.file_patch(
                    entry["hash"],
                    project_path,
                    previous_repo_path=previous_path,
                )
                if patch_result.get("available"):
                    patch = str(patch_result.get("patch", ""))

        commits.append(
            {
                **entry,
                "path": path,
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
        )
        if previous_path is not None:
            tracked_path = previous_path

    return {**result, "project": str(project), "commits": commits}


__all__ = ["analyze"]
