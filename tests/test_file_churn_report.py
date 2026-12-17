import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from codebase_atlas.history import GitHistory


def git(repository: Path, *arguments: str, date: str | None = None) -> str:
    environment = os.environ.copy()
    if date is not None:
        environment["GIT_AUTHOR_DATE"] = date
        environment["GIT_COMMITTER_DATE"] = date
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    )
    return result.stdout.strip()


class FileChurnHistoryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.repository = Path(self.temporary_directory.name) / "project"
        self.repository.mkdir()
        git(self.repository, "init", "-q")
        git(self.repository, "config", "user.name", "Atlas Fixture")
        git(self.repository, "config", "user.email", "fixture@example.invalid")

        self._write("src/hot.py", "VALUE = 0\n")
        self._write("src/warm.py", "VALUE = 0\n")
        self._write("src/cold.py", "VALUE = 0\n")
        self._write("src/late.py", "VALUE = 0\n")
        self.base_commit = self._commit("创建基线", "2025-01-01T12:00:00+00:00")

        self._write("src/cold.py", "VALUE = 1\n")
        self._commit("在起始日修改冷门文件", "2025-01-02T00:00:00+00:00")

        self._write("src/hot.py", "VALUE = 1\n")
        git(self.repository, "add", "src/hot.py")
        self._write("src/hot.py", "VALUE = 2\n")
        self._write("src/warm.py", "VALUE = 1\n")
        self.first_change = self._commit(
            "修改热点和温和文件", "2025-01-02T12:00:00+00:00"
        )

        self._write("src/hot.py", "VALUE = 3\n")
        self._write("src/warm.py", "VALUE = 2\n")
        self._commit("在结束日修改热点和温和文件", "2025-01-03T23:59:59+00:00")

        self._write("src/hot.py", "VALUE = 4\n")
        self.range_end = self._commit(
            "在下一日修改热点文件", "2025-01-04T00:00:00+00:00"
        )

        self._write("src/hot.py", "VALUE = 5\n")
        self._write("src/late.py", "VALUE = 1\n")
        self._commit("修改选定日期范围之后的文件", "2025-01-05T12:00:00+00:00")

    def _write(self, path: str, content: str) -> None:
        target = self.repository / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    def _commit(self, message: str, date: str) -> str:
        git(self.repository, "add", "--all")
        git(self.repository, "commit", "-qm", message, date=date)
        return git(self.repository, "rev-parse", "HEAD")

    @staticmethod
    def _counts(report: dict[str, object]) -> dict[str, int]:
        return {str(entry["path"]): int(entry["changes"]) for entry in report["files"]}

    def test_revision_range_counts_each_path_once_per_commit(self) -> None:
        report = GitHistory(self.repository).file_churn(
            revision_range=f"{self.base_commit}..{self.range_end}"
        )

        self.assertTrue(report["available"], report.get("reason"))
        self.assertEqual(
            self._counts(report),
            {"src/hot.py": 3, "src/warm.py": 2, "src/cold.py": 1},
        )

    def test_date_range_includes_both_calendar_boundary_days(self) -> None:
        report = GitHistory(self.repository).file_churn(
            since="2025-01-02", until="2025-01-03"
        )

        self.assertTrue(report["available"], report.get("reason"))
        self.assertEqual(
            self._counts(report),
            {"src/hot.py": 2, "src/warm.py": 2, "src/cold.py": 1},
        )


if __name__ == "__main__":
    unittest.main()
