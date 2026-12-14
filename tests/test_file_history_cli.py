import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from codebase_atlas.cli import main
from codebase_atlas.history import GitHistory


def git(
    repository: Path, *arguments: str, date: str = "2024-01-01T10:00:00+00:00"
) -> str:
    environment = os.environ.copy()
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


class FileHistoryCliSmokeTest(unittest.TestCase):
    def test_nested_project_history_keeps_patches_before_incoming_rename(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            repository = Path(temporary_directory)
            git(repository, "init", "-q")
            git(repository, "config", "user.name", "Atlas 测试作者")
            git(repository, "config", "user.email", "atlas-fixture")

            old_source = repository / "outside" / "engine.py"
            old_source.parent.mkdir()
            old_source.write_text(
                "def total(price):\n    return price * 2\n", encoding="utf-8"
            )
            git(repository, "add", "outside/engine.py")
            git(
                repository,
                "commit",
                "-qm",
                "创建项目外的计算模块",
                date="2024-01-01T10:00:00+00:00",
            )
            initial_commit = git(repository, "rev-parse", "HEAD")

            project = repository / "workspace" / "package"
            project.mkdir(parents=True)
            git(repository, "mv", "outside/engine.py", "workspace/package/engine.py")
            git(
                repository,
                "commit",
                "-qm",
                "将模块移入扫描项目",
                date="2024-02-01T10:00:00+00:00",
            )

            source = project / "engine.py"
            source.write_text(
                "def total(price):\n    return price * 3\n", encoding="utf-8"
            )
            git(repository, "add", "workspace/package/engine.py")
            git(
                repository,
                "commit",
                "-qm",
                "调整总价倍率",
                date="2024-03-01T10:00:00+00:00",
            )

            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(
                    main(
                        [
                            "history",
                            "file",
                            "engine.py",
                            "--repo",
                            str(project),
                            "--commit",
                            initial_commit,
                            "--json",
                        ]
                    ),
                    0,
                )

            history = json.loads(output.getvalue())
            original = next(
                commit
                for commit in history["commits"]
                if commit["hash"] == initial_commit
            )
            self.assertIn("+    return price * 2", original["patch"])
            self.assertEqual(original["additions"], 2)
            self.assertEqual(original["files"], ["outside/engine.py"])
            self.assertIn("+    return price * 2", history["selected_commit"]["patch"])

            current = history["commits"][0]
            self.assertEqual(current["files"], ["engine.py"])
            self.assertEqual(current["changes"][0]["path"], "engine.py")

    def test_records_normalize_git_timestamps(self) -> None:
        for timestamp, expected in (
            ("2024-02-03T12:30:00Z", "2024-02-03T12:30:00+00:00"),
            ("2024-02-03T12:30:00+00:00", "2024-02-03T12:30:00+00:00"),
            ("2024-02-03T12:30:00+08:00", "2024-02-03T12:30:00+08:00"),
            ("invalid-date", "invalid-date"),
        ):
            with self.subTest(timestamp=timestamp):
                output = "\x1f".join(
                    ["a" * 40, "a" * 7, "调整时间格式", "Atlas 测试作者", timestamp]
                )
                self.assertEqual(GitHistory._records(output)[0]["date"], expected)

    def test_limit_metadata_and_selected_commit_diff(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            repository = Path(temporary_directory)
            git(repository, "init", "-q")
            git(repository, "config", "user.name", "Atlas 测试作者")
            git(repository, "config", "user.email", "atlas-fixture")

            source = repository / "engine.py"
            source.write_text(
                "def total(price):\n    return price * 2\n", encoding="utf-8"
            )
            git(repository, "add", "engine.py")
            git(
                repository,
                "commit",
                "-qm",
                "新增总价计算",
                date="2024-01-01T10:00:00+00:00",
            )
            initial_commit = git(repository, "rev-parse", "HEAD")

            source.write_text(
                "def total(price):\n    return price * 3\n", encoding="utf-8"
            )
            git(repository, "add", "engine.py")
            git(
                repository,
                "commit",
                "-qm",
                "调整总价倍率",
                date="2024-02-03T12:30:00+00:00",
            )
            changed_commit = git(repository, "rev-parse", "HEAD")

            (repository / "unrelated.py").write_text("VALUE = 1\n", encoding="utf-8")
            git(repository, "add", "unrelated.py")
            git(
                repository,
                "commit",
                "-qm",
                "新增无关模块",
                date="2024-03-04T09:00:00+00:00",
            )

            history_output = io.StringIO()
            with contextlib.redirect_stdout(history_output):
                self.assertEqual(
                    main(
                        [
                            "history",
                            "file",
                            "engine.py",
                            "--repo",
                            str(repository),
                            "--limit",
                            "1",
                            "--commit",
                            initial_commit,
                            "--json",
                        ]
                    ),
                    0,
                )
            history = json.loads(history_output.getvalue())
            self.assertEqual(len(history["commits"]), 1)
            latest = history["commits"][0]
            self.assertEqual(latest["hash"], changed_commit)
            self.assertEqual(latest["subject"], "调整总价倍率")
            self.assertEqual(latest["author"], "Atlas 测试作者")
            self.assertEqual(latest["date"], "2024-02-03T12:30:00+00:00")
            self.assertEqual(latest["files"], ["engine.py"])
            selected = history["selected_commit"]
            self.assertEqual(selected["hash"], initial_commit)
            self.assertEqual(selected["subject"], "新增总价计算")
            self.assertEqual(selected["files"], ["engine.py"])
            self.assertIn("+def total(price):", selected["patch"])
            self.assertIn("+    return price * 2", selected["patch"])


if __name__ == "__main__":
    unittest.main()
