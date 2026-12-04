from __future__ import annotations

import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

_COMMIT_FORMAT = "%H%x1f%h%x1f%s%x1f%an%x1f%aI"


class HistoryError(ValueError):
    """A Git history request could not be completed."""


class GitHistory:
    def __init__(self, project: str | Path) -> None:
        self.project = Path(project).expanduser().resolve()
        self.git_root: Path | None = None
        self.reason: str | None = None
        if not self.project.is_dir():
            self.reason = f"Directory does not exist: {self.project}"
            return
        try:
            result = subprocess.run(
                ["git", "-C", str(self.project), "rev-parse", "--show-toplevel"],
                check=False,
                capture_output=True,
                text=True,
                timeout=10,
            )
        except FileNotFoundError:
            self.reason = "Git is not installed."
            return
        except subprocess.TimeoutExpired:
            self.reason = "Git did not respond while locating the repository."
            return
        if result.returncode:
            self.reason = "History is unavailable because this directory is not in a Git repository."
            return
        self.git_root = Path(result.stdout.strip()).resolve()

    @property
    def available(self) -> bool:
        return self.git_root is not None

    def _run(self, *args: str, timeout: int = 20) -> str:
        if self.git_root is None:
            raise HistoryError(self.reason or "Git history is unavailable.")
        try:
            result = subprocess.run(
                ["git", "-C", str(self.git_root), *args],
                check=False,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout,
            )
        except FileNotFoundError as error:
            raise HistoryError("Git is not installed.") from error
        except subprocess.TimeoutExpired as error:
            raise HistoryError("The Git history request timed out.") from error
        if result.returncode:
            message = (
                result.stderr.strip() or "Git could not read the requested history."
            )
            raise HistoryError(message)
        return result.stdout

    def _path(self, value: str) -> str:
        normalized = value.replace("\\", "/")
        if not normalized:
            raise HistoryError("A repository-relative file path is required.")
        path = PurePosixPath(normalized)
        if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
            raise HistoryError("Use a repository-relative file path without '..'.")
        try:
            project_prefix = self.project.relative_to(self.git_root).as_posix()
        except ValueError as error:
            raise HistoryError(
                "The scanned project is outside its Git working tree."
            ) from error
        if project_prefix == ".":
            return path.as_posix()
        return f"{project_prefix}/{path.as_posix()}"

    @staticmethod
    def _records(output: str) -> list[dict[str, str]]:
        commits = []
        for line in output.splitlines():
            fields = line.split("\x1f", 4)
            if len(fields) != 5 or not re.fullmatch(r"[0-9a-f]{40,64}", fields[0]):
                continue
            full_hash, short_hash, subject, author, date = fields
            commits.append(
                {
                    "hash": full_hash,
                    "short_hash": short_hash,
                    "subject": subject,
                    "author": author,
                    "date": date,
                }
            )
        return commits

    def _commit_files(self, revision: str) -> list[dict[str, str]]:
        output = self._run(
            "diff-tree",
            "--root",
            "--no-commit-id",
            "--name-status",
            "-r",
            "-z",
            "--no-renames",
            revision,
        )
        fields = output.split("\x00")
        files = []
        index = 0
        while index + 1 < len(fields):
            status, path = fields[index : index + 2]
            if status and path:
                files.append({"path": path, "status": status})
            index += 2
        return files

    def file_history(
        self,
        path: str,
        *,
        start: int | None = None,
        end: int | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        if not self.available:
            return {
                "available": False,
                "reason": self.reason,
                "path": path,
                "commits": [],
            }
        try:
            repo_path = self._path(path)
            bounded_limit = min(max(int(limit), 1), 100)
            if start is not None and end is not None:
                output = self._run(
                    "log",
                    f"--format={_COMMIT_FORMAT}",
                    f"-L{int(start)},{int(end)}:{repo_path}",
                    f"-{bounded_limit}",
                )
            else:
                output = self._run(
                    "log",
                    "--follow",
                    f"--format={_COMMIT_FORMAT}",
                    f"-{bounded_limit}",
                    "--",
                    f":(literal){repo_path}",
                )
            commits = self._records(output)
            for commit in commits:
                commit["files"] = [
                    item["path"] for item in self._commit_files(commit["hash"])
                ]
            return {"available": True, "path": path, "commits": commits}
        except (HistoryError, ValueError) as error:
            return {
                "available": False,
                "reason": str(error),
                "path": path,
                "commits": [],
            }

    def commit(self, revision: str) -> dict[str, Any]:
        try:
            full_hash = self._run(
                "rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}"
            ).strip()
            metadata = self._records(
                self._run("show", "-s", f"--format={_COMMIT_FORMAT}", full_hash)
            )
            if not metadata:
                raise HistoryError(f"Commit not found: {revision}")
            commit = metadata[0]
            files = self._commit_files(full_hash)
            for item in files:
                patch = self._run(
                    "show",
                    "--format=",
                    "--no-ext-diff",
                    "--no-renames",
                    "--unified=3",
                    full_hash,
                    "--",
                    f":(literal){item['path']}",
                    timeout=30,
                )
                item["patch"] = patch
                item["additions"] = sum(
                    1
                    for line in patch.splitlines()
                    if line.startswith("+") and not line.startswith("+++")
                )
                item["deletions"] = sum(
                    1
                    for line in patch.splitlines()
                    if line.startswith("-") and not line.startswith("---")
                )
            commit["files"] = files
            return {"available": True, "commit": commit}
        except (HistoryError, ValueError) as error:
            return {"available": False, "reason": str(error)}

    def blame(self, path: str, start: int, end: int | None = None) -> dict[str, Any]:
        if not self.available:
            return {
                "available": False,
                "reason": self.reason,
                "path": path,
                "blame": [],
            }
        try:
            repo_path = self._path(path)
            first = max(1, int(start))
            last = max(first, int(end if end is not None else first))
            output = self._run(
                "blame", "--line-porcelain", f"-L{first},{last}", "--", repo_path
            )
            lines = []
            block: dict[str, str] = {}
            for line in output.splitlines():
                if line.startswith("\t"):
                    if block:
                        timestamp = int(block.get("author-time", "0"))
                        block["date"] = datetime.fromtimestamp(
                            timestamp, timezone.utc
                        ).isoformat()
                        lines.append(
                            {
                                "line": int(block["final-line"]),
                                "author": block.get("author", "Unknown"),
                                "date": block["date"],
                                "hash": block["hash"],
                                "short_hash": block["hash"][:7],
                                "text": line[1:],
                            }
                        )
                        block = {}
                elif not block:
                    fields = line.split()
                    if len(fields) >= 3 and re.fullmatch(r"[0-9a-f]{40,64}", fields[0]):
                        block = {"hash": fields[0], "final-line": fields[2]}
                elif " " in line:
                    key, value = line.split(" ", 1)
                    if key in {"author", "author-time"}:
                        block[key] = value
            return {"available": True, "path": path, "blame": lines}
        except (HistoryError, ValueError, OSError, OverflowError) as error:
            return {"available": False, "reason": str(error), "path": path, "blame": []}
