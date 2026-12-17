from __future__ import annotations

import re
import subprocess
from datetime import date, datetime, timezone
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
    def _normalize_commit_date(value: str) -> str:
        normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
        try:
            return datetime.fromisoformat(normalized).isoformat()
        except ValueError:
            return value

    @staticmethod
    def _normalize_date_bound(value: str, *, end_of_day: bool) -> str:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return value
        day = date.fromisoformat(value)
        time = "23:59:59" if end_of_day else "00:00:00"
        return f"{day.isoformat()}T{time}Z"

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
                    "date": GitHistory._normalize_commit_date(date),
                }
            )
        return commits

    def _commit_files(
        self, revision: str, *, detect_renames: bool = False
    ) -> list[dict[str, str]]:
        rename_option = "--find-renames" if detect_renames else "--no-renames"
        output = self._run(
            "diff-tree",
            "--root",
            "--no-commit-id",
            "--name-status",
            "-r",
            "-z",
            rename_option,
            revision,
        )
        fields = output.split("\x00")
        files = []
        index = 0
        while index < len(fields):
            status = fields[index]
            index += 1
            if not status:
                continue
            if status.startswith(("R", "C")):
                if index + 1 >= len(fields):
                    break
                previous_path, path = fields[index : index + 2]
                index += 2
                files.append(
                    {"path": path, "status": status, "previous_path": previous_path}
                )
            elif index < len(fields) and fields[index]:
                files.append({"path": fields[index], "status": status})
                index += 1
        return files

    def file_churn(
        self,
        *,
        revision_range: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Count how many commits changed each file in the selected scope."""
        if revision_range is not None and (since is not None or until is not None):
            scope = f"提交范围：{revision_range}"
            return {
                "available": False,
                "reason": "提交范围和日期范围不能同时指定。",
                "scope": scope,
                "files": [],
            }

        if revision_range is not None:
            scope = f"提交范围：{revision_range}"
        elif since is not None or until is not None:
            scope = f"日期范围：{since or '最早提交'} 至 {until or '当前时间'}"
        else:
            scope = "HEAD 可达的全部提交"

        if not self.available:
            return {
                "available": False,
                "reason": self.reason,
                "scope": scope,
                "files": [],
            }

        try:
            if revision_range is not None and not revision_range.strip():
                raise HistoryError("A non-empty Git revision range is required.")
            bounded_limit = min(max(int(limit), 1), 100)
            project_prefix = self.project.relative_to(self.git_root).as_posix()
            log_args = [
                "log",
                "--format=%H%x00",
                "--name-status",
                "-z",
                "--no-renames",
            ]
            if since is not None:
                log_args.append(
                    f"--since={self._normalize_date_bound(since, end_of_day=False)}"
                )
            if until is not None:
                log_args.append(
                    f"--until={self._normalize_date_bound(until, end_of_day=True)}"
                )
            if revision_range is not None:
                log_args.extend(["--end-of-options", revision_range])
            if project_prefix != ".":
                log_args.extend(["--", f":(top,literal){project_prefix}/"])

            output = self._run(*log_args)
            changes: dict[str, int] = {}
            commit_paths: set[str] = set()
            expecting_path = False

            def count_commit_paths() -> None:
                for path in commit_paths:
                    if project_prefix != ".":
                        prefix = f"{project_prefix}/"
                        if not path.startswith(prefix):
                            continue
                        path = path[len(prefix) :]
                    changes[path] = changes.get(path, 0) + 1
                commit_paths.clear()

            for field in output.split("\x00"):
                if expecting_path:
                    if field:
                        commit_paths.add(field)
                    expecting_path = False
                    continue
                normalized = field.strip("\r\n")
                if re.fullmatch(r"[0-9a-f]{40,64}", normalized):
                    count_commit_paths()
                elif normalized in {"A", "D", "M", "T", "U", "X", "B"}:
                    expecting_path = True

            count_commit_paths()

            files = [
                {"path": path, "changes": count}
                for path, count in sorted(
                    changes.items(), key=lambda item: (-item[1], item[0])
                )[:bounded_limit]
            ]
            return {"available": True, "scope": scope, "files": files}
        except (HistoryError, ValueError) as error:
            return {
                "available": False,
                "reason": str(error),
                "scope": scope,
                "files": [],
            }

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
                    "--date-order",
                    f"--format={_COMMIT_FORMAT}",
                    f"-L{int(start)},{int(end)}:{repo_path}",
                    f"-{bounded_limit}",
                )
            else:
                output = self._run(
                    "log",
                    "--follow",
                    "--date-order",
                    f"--format={_COMMIT_FORMAT}",
                    f"-{bounded_limit}",
                    "--",
                    f":(literal){repo_path}",
                )
            commits = self._records(output)
            for commit in commits:
                changes = self._commit_files(commit["hash"], detect_renames=True)
                commit["changes"] = changes
                commit["files"] = [item["path"] for item in changes]
                commit["renames"] = [
                    {"from": item["previous_path"], "to": item["path"]}
                    for item in changes
                    if "previous_path" in item
                ]
            return {"available": True, "path": path, "commits": commits}
        except (HistoryError, ValueError) as error:
            return {
                "available": False,
                "reason": str(error),
                "path": path,
                "commits": [],
            }

    def head_line_range(self, path: str, start: int, end: int) -> tuple[int, int]:
        """Map working-tree line numbers to HEAD, accounting for local edits."""
        repo_path = self._path(path)
        diff = self._run(
            "diff",
            "--unified=0",
            "--no-ext-diff",
            "HEAD",
            "--",
            f":(literal){repo_path}",
        )
        hunks = []
        for line in diff.splitlines():
            match = re.match(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
            if match:
                old_start, old_count, new_start, new_count = match.groups()
                hunks.append(
                    (
                        int(old_start),
                        int(old_count) if old_count is not None else 1,
                        int(new_start),
                        int(new_count) if new_count is not None else 1,
                    )
                )

        def map_line(line: int) -> int:
            offset = 0
            for old_start, old_count, new_start, new_count in hunks:
                if line < new_start:
                    break
                if new_count and line < new_start + new_count:
                    return max(1, old_start + min(line - new_start, old_count - 1))
                offset += old_count - new_count
            return max(1, line + offset)

        return map_line(start), map_line(end)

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

    def file_patch(
        self,
        revision: str,
        path: str,
        *,
        previous_repo_path: str | None = None,
    ) -> dict[str, Any]:
        """Return one file's patch, including both paths when it was renamed."""
        try:
            return self.file_patch_by_repo_path(
                revision,
                self._path(path),
                previous_repo_path=previous_repo_path,
            )
        except (HistoryError, ValueError) as error:
            return {"available": False, "reason": str(error), "patch": ""}

    def file_patch_by_repo_path(
        self,
        revision: str,
        repo_path: str,
        *,
        previous_repo_path: str | None = None,
    ) -> dict[str, Any]:
        """Return one file patch when its Git path is outside the scanned project."""
        try:
            full_hash = self._run(
                "rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}"
            ).strip()
            normalized_repo_path = repo_path.replace("\\", "/")
            path = PurePosixPath(normalized_repo_path)
            if (
                not normalized_repo_path
                or path.is_absolute()
                or any(
                    part in {"", ".", ".."} for part in normalized_repo_path.split("/")
                )
            ):
                raise HistoryError("Use a repository-relative file path without '..'.")
            normalized_repo_path = path.as_posix()
            pathspecs = [f":(literal){normalized_repo_path}"]
            if previous_repo_path is not None:
                normalized_previous_path = previous_repo_path.replace("\\", "/")
                previous_path = PurePosixPath(normalized_previous_path)
                if (
                    not normalized_previous_path
                    or previous_path.is_absolute()
                    or any(
                        part in {"", ".", ".."}
                        for part in normalized_previous_path.split("/")
                    )
                ):
                    raise HistoryError("Use a repository-relative previous file path.")
                pathspecs.append(f":(literal){previous_path.as_posix()}")
            patch = self._run(
                "show",
                "--format=",
                "--no-ext-diff",
                "--find-renames",
                "--unified=3",
                full_hash,
                "--",
                *pathspecs,
                timeout=30,
            )
            return {"available": True, "patch": patch}
        except (HistoryError, ValueError) as error:
            return {"available": False, "reason": str(error), "patch": ""}

    def line_patches(
        self,
        path: str,
        start: int,
        end: int,
        *,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Return patches for a line range, keyed by the commits that changed it."""
        try:
            repo_path = self._path(path)
            first = max(1, int(start))
            last = max(first, int(end))
            bounded_limit = min(max(int(limit), 1), 100)
            output = self._run(
                "log",
                "--format=%H",
                f"-L{first},{last}:{repo_path}",
                f"-{bounded_limit}",
                timeout=30,
            )
            markers = list(re.finditer(r"(?m)^([0-9a-f]{40,64})$", output))
            patches = {}
            for index, marker in enumerate(markers):
                segment_end = (
                    markers[index + 1].start()
                    if index + 1 < len(markers)
                    else len(output)
                )
                segment = output[marker.end() : segment_end]
                diff_start = segment.find("diff --git ")
                patches[marker.group(1)] = (
                    segment[diff_start:].rstrip() + "\n" if diff_start >= 0 else ""
                )
            return {"available": True, "patches": patches}
        except (HistoryError, ValueError) as error:
            return {"available": False, "reason": str(error), "patches": {}}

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
