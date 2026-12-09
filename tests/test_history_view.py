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


def git(repository: Path, *arguments: str, date: str) -> str:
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


class HistoryViewSmokeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.repository = Path(self.temporary_directory.name) / "project"
        self.repository.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repository)], check=True)
        git(
            self.repository,
            "config",
            "user.name",
            "Atlas 测试作者",
            date="2024-01-01T10:00:00+00:00",
        )
        git(
            self.repository,
            "config",
            "user.email",
            "fixture",
            date="2024-01-01T10:00:00+00:00",
        )

        self.source = self.repository / "engine.py"
        self.source.write_text(
            "def calculate_total(price):\n    return price * 2\n\n"
            "class Calculator:\n"
            "    def apply_tax(self, price):\n"
            "        return price * 2\n",
            encoding="utf-8",
        )
        git(self.repository, "add", "engine.py", date="2024-01-01T10:00:00+00:00")
        git(
            self.repository,
            "commit",
            "-qm",
            "新增总价计算",
            date="2024-01-01T10:00:00+00:00",
        )

        self.source.write_text(
            "def calculate_total(price):\n    return price * 3\n\n"
            "class Calculator:\n"
            "    def apply_tax(self, price):\n"
            "        return price * 1.1\n",
            encoding="utf-8",
        )
        git(self.repository, "add", "engine.py", date="2024-02-03T12:30:00+00:00")
        git(
            self.repository,
            "commit",
            "-qm",
            "调整总价倍率",
            date="2024-02-03T12:30:00+00:00",
        )
        self.changed_commit = git(
            self.repository,
            "rev-parse",
            "HEAD",
            date="2024-02-03T12:30:00+00:00",
        )

    def run_view(self, query: str, report: Path) -> str:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(
                main(
                    [
                        "history",
                        "view",
                        query,
                        "--repo",
                        str(self.repository),
                        "--html",
                        str(report),
                    ]
                ),
                0,
            )
        self.assertTrue(report.is_file())
        return output.getvalue()

    def test_file_and_function_queries_generate_offline_timeline(self) -> None:
        file_report = Path(self.temporary_directory.name) / "file-history.html"
        terminal = self.run_view("engine.py", file_report)
        self.assertIn("调整总价倍率", terminal)
        self.assertIn("engine.py", terminal)
        self.assertIn("Atlas 测试作者", terminal)

        html = file_report.read_text(encoding="utf-8")
        self.assertIn("<!doctype html", html.lower())
        self.assertIn(self.changed_commit[:7], html)
        self.assertIn("调整总价倍率", html)
        self.assertIn("Atlas 测试作者", html)
        self.assertIn("2024-02-03", html)
        self.assertIn("price * 2", html)
        self.assertIn("price * 3", html)
        self.assertIn("engine.py#L1", html)
        self.assertIn('id="L2"', html)
        self.assertIn("<details", html)

        function_report = Path(self.temporary_directory.name) / "function-history.html"
        self.run_view("calculate_total", function_report)
        function_html = function_report.read_text(encoding="utf-8")
        self.assertIn("calculate_total", function_html)
        self.assertIn("调整总价倍率", function_html)
        self.assertIn("engine.py#L1", function_html)

        class_report = Path(self.temporary_directory.name) / "class-history.html"
        self.run_view("Calculator", class_report)
        class_html = class_report.read_text(encoding="utf-8")
        self.assertIn("调整总价倍率", class_html)
        self.assertIn("engine.py#L4", class_html)

        self.source.write_text(
            "# 尚未提交的前置注释一\n# 尚未提交的前置注释二\n"
            + self.source.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        self.assertEqual(
            GitHistory(self.repository).head_line_range("engine.py", 3, 4),
            (1, 2),
        )
        changed_worktree_report = (
            Path(self.temporary_directory.name) / "changed-worktree-history.html"
        )
        terminal = self.run_view("calculate_total", changed_worktree_report)
        changed_worktree_html = changed_worktree_report.read_text(encoding="utf-8")
        self.assertIn("调整总价倍率", terminal)
        self.assertIn("调整总价倍率", changed_worktree_html)
        self.assertIn("engine.py#L3", changed_worktree_html)

    def test_view_help_is_registered(self) -> None:
        help_output = io.StringIO()
        with (
            contextlib.redirect_stdout(help_output),
            self.assertRaises(SystemExit) as exit_info,
        ):
            main(["history", "view", "--help"])
        self.assertEqual(exit_info.exception.code, 0)
        help_text = help_output.getvalue()
        self.assertIn("view", help_text)
        self.assertIn("--html", help_text)
        self.assertIn("提交", help_text)

    def test_json_output_stays_machine_readable_with_html(self) -> None:
        report = Path(self.temporary_directory.name) / "json-history.html"
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(
                main(
                    [
                        "history",
                        "view",
                        "engine.py",
                        "--repo",
                        str(self.repository),
                        "--format",
                        "json",
                        "--html",
                        str(report),
                    ]
                ),
                0,
            )
        result = json.loads(output.getvalue())
        self.assertTrue(result["available"])
        self.assertTrue(report.is_file())

    def test_file_timeline_keeps_patches_before_a_rename(self) -> None:
        git(
            self.repository,
            "mv",
            "engine.py",
            "pricing.py",
            date="2024-03-01T09:00:00+00:00",
        )
        git(
            self.repository,
            "commit",
            "-qm",
            "重命名价格模块",
            date="2024-03-01T09:00:00+00:00",
        )

        report = Path(self.temporary_directory.name) / "renamed-history.html"
        terminal = self.run_view("pricing.py", report)
        self.assertIn("重命名价格模块", terminal)
        self.assertIn("调整总价倍率", terminal)

        html = report.read_text(encoding="utf-8")
        self.assertIn("price * 2", html)
        self.assertIn("price * 3", html)

        file_result = self.run_json_view("pricing.py")
        rename_commit = file_result["commits"][0]
        self.assertEqual(rename_commit["subject"], "重命名价格模块")
        self.assertEqual(rename_commit["additions"], 0)
        self.assertEqual(rename_commit["deletions"], 0)

        symbol_result = self.run_json_view("calculate_total", kind="symbol")
        changed_commit = next(
            commit
            for commit in symbol_result["commits"]
            if commit["hash"] == self.changed_commit
        )
        self.assertIn("price * 2", changed_commit["patch"])
        self.assertIn("price * 3", changed_commit["patch"])
        self.assertNotIn("1.1", changed_commit["patch"])
        self.assertEqual(changed_commit["additions"], 1)
        self.assertEqual(changed_commit["deletions"], 1)

    def run_json_view(self, query: str, *, kind: str = "auto") -> dict[str, object]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(
                main(
                    [
                        "history",
                        "view",
                        query,
                        "--repo",
                        str(self.repository),
                        "--kind",
                        kind,
                        "--format",
                        "json",
                    ]
                ),
                0,
            )
        return json.loads(output.getvalue())


if __name__ == "__main__":
    unittest.main()
