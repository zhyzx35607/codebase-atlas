import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.request import urlopen

from codebase_atlas.cli import main
from codebase_atlas.indexer import scan
from codebase_atlas.server import _project_root


def git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


class HistoryCommandTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.repository = Path(self.temporary_directory.name) / "project"
        self.repository.mkdir()
        git(self.repository, "init", "-q")
        git(self.repository, "config", "user.name", "Atlas Fixture")
        git(self.repository, "config", "user.email", "fixture")

        self.source = self.repository / "engine.py"
        self.source.write_text(
            "def calculate_total(price):\n    return price * 2\n",
            encoding="utf-8",
        )
        git(self.repository, "add", "engine.py")
        git(self.repository, "commit", "-qm", "新增总价计算函数")
        self.initial_commit = git(self.repository, "rev-parse", "HEAD")

        self.source.write_text(
            "def calculate_total(price):\n    return price * 3\n",
            encoding="utf-8",
        )
        (self.repository / "README.md").write_text(
            "Totals use a 3x multiplier.\n", encoding="utf-8"
        )
        git(self.repository, "add", "engine.py", "README.md")
        git(self.repository, "commit", "-qm", "调整总价计算逻辑")
        self.changed_commit = git(self.repository, "rev-parse", "HEAD")

        (self.repository / "sibling.py").write_text(
            "def helper():\n    return True\n", encoding="utf-8"
        )
        git(self.repository, "add", "sibling.py")
        git(self.repository, "commit", "-qm", "新增辅助函数")

    def run_json(self, *arguments: str) -> dict[str, object]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main([*arguments, "--json"]), 0)
        return json.loads(output.getvalue())

    def test_history_root_uses_existing_index_without_source_root_sidecar(self) -> None:
        atlas = Path(self.temporary_directory.name) / "legacy-atlas"
        atlas.mkdir()
        (atlas / "index.json").write_text(
            json.dumps({"source_root": "../project"}), encoding="utf-8"
        )

        self.assertEqual(_project_root(atlas), self.repository)

    def test_file_symbol_commit_and_blame_commands_show_real_history(self) -> None:
        file_history = self.run_json(
            "history", "file", "engine.py", "--repo", str(self.repository)
        )
        self.assertTrue(file_history["available"])
        self.assertIn("调整总价计算逻辑", file_history["commits"][0]["subject"])
        self.assertEqual(file_history["commits"][0]["hash"], self.changed_commit)

        symbol_history = self.run_json(
            "history", "symbol", "calculate_total", "--repo", str(self.repository)
        )
        self.assertTrue(symbol_history["available"])
        self.assertEqual(symbol_history["symbol"]["path"], "engine.py")
        self.assertIn("调整总价计算逻辑", symbol_history["commits"][0]["subject"])

        commit = self.run_json(
            "history", "commit", self.changed_commit, "--repo", str(self.repository)
        )
        self.assertTrue(commit["available"])
        changed_paths = {item["path"] for item in commit["commit"]["files"]}
        self.assertEqual(changed_paths, {"engine.py", "README.md"})
        patches = "\n".join(item["patch"] for item in commit["commit"]["files"])
        self.assertIn("price * 2", patches)
        self.assertIn("price * 3", patches)

        blame = self.run_json(
            "history",
            "blame",
            "engine.py",
            "--repo",
            str(self.repository),
            "--line",
            "2",
        )
        self.assertTrue(blame["available"])
        owned_line = next(item for item in blame["blame"] if item["line"] == 2)
        self.assertEqual(owned_line["author"], "Atlas Fixture")
        self.assertEqual(owned_line["hash"], self.changed_commit)
        self.assertIn("price * 3", owned_line["text"])

        terminal = io.StringIO()
        with contextlib.redirect_stdout(terminal):
            self.assertEqual(
                main(["history", "file", "engine.py", "--repo", str(self.repository)]),
                0,
            )
        self.assertIn("调整总价计算逻辑", terminal.getvalue())
        self.assertIn("engine.py", terminal.getvalue())
        self.assertIn("Atlas Fixture", terminal.getvalue())
        self.assertIn("新增 1 行，删除 1 行", terminal.getvalue())

        report = Path(self.temporary_directory.name) / "engine-history.html"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                main(
                    [
                        "history",
                        "file",
                        "engine.py",
                        "--repo",
                        str(self.repository),
                        "--html",
                        str(report),
                    ]
                ),
                0,
            )
        html = report.read_text(encoding="utf-8")
        self.assertIn("调整总价计算逻辑", html)
        self.assertIn("price * 2", html)
        self.assertIn("price * 3", html)
        self.assertIn("<details", html)

        range_result = self.run_json(
            "history",
            "file",
            "engine.py",
            "--repo",
            str(self.repository),
            "--start",
            "2",
            "--end",
            "2",
        )
        self.assertEqual(
            [item["hash"] for item in range_result["commits"]],
            [self.changed_commit, self.initial_commit],
        )
        self.assertEqual(range_result["commits"][0]["additions"], 1)
        self.assertEqual(range_result["commits"][0]["deletions"], 1)
        self.assertIn("price * 2", range_result["commits"][1]["patch"])

        range_report = Path(self.temporary_directory.name) / "engine-line-history.html"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                main(
                    [
                        "history",
                        "file",
                        "engine.py",
                        "--repo",
                        str(self.repository),
                        "--start",
                        "2",
                        "--end",
                        "2",
                        "--html",
                        str(range_report),
                    ]
                ),
                0,
            )
        range_html = range_report.read_text(encoding="utf-8")
        self.assertIn("调整总价计算逻辑", range_html)
        self.assertIn("新增总价计算函数", range_html)
        self.assertIn("+1", range_html)

    def test_non_git_directory_reports_history_unavailable(self) -> None:
        project = Path(self.temporary_directory.name) / "plain"
        project.mkdir()
        (project / "engine.py").write_text(
            "def calculate_total(price):\n    return price\n", encoding="utf-8"
        )

        result = self.run_json("history", "file", "engine.py", "--repo", str(project))
        self.assertFalse(result["available"])
        self.assertTrue(result["reason"])

    def test_commit_details_keep_both_sides_of_a_rename(self) -> None:
        git(self.repository, "mv", "engine.py", "pricing.py")
        git(self.repository, "commit", "-qm", "重命名引擎模块")

        result = self.run_json(
            "history", "commit", "HEAD", "--repo", str(self.repository)
        )

        self.assertTrue(result["available"])
        files = result["commit"]["files"]
        self.assertEqual({item["path"] for item in files}, {"engine.py", "pricing.py"})
        self.assertEqual({item["status"] for item in files}, {"A", "D"})
        patches = {item["path"]: item["patch"] for item in files}
        self.assertIn("-def calculate_total(price):", patches["engine.py"])
        self.assertIn("+def calculate_total(price):", patches["pricing.py"])
        summaries = {item["path"]: item for item in files}
        self.assertGreater(summaries["engine.py"]["deletions"], 0)
        self.assertGreater(summaries["pricing.py"]["additions"], 0)

    def test_served_explorer_exposes_history_blame_and_commit_diffs(self) -> None:
        atlas = Path(self.temporary_directory.name) / "atlas"
        scan(self.repository, atlas)
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "codebase_atlas",
                "serve",
                str(atlas),
                "--port",
                "0",
            ],
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            serving_line = server.stdout.readline() if server.stdout else ""
            self.assertIn("http://127.0.0.1:", serving_line)
            base_url = serving_line.split(" at ", 1)[1].strip().rstrip("/") + "/"
            with urlopen(base_url) as response:
                page = response.read().decode("utf-8")
            self.assertIn("文件历史", page)

            with urlopen(
                f"{base_url}api/history?path=engine.py&start=1&end=2"
            ) as response:
                history = json.loads(response.read())
            self.assertTrue(history["available"])
            self.assertEqual(history["blame"][1]["hash"], self.changed_commit)

            with urlopen(
                f"{base_url}api/commit?hash={self.changed_commit}"
            ) as response:
                commit = json.loads(response.read())
            self.assertEqual(
                {item["path"] for item in commit["commit"]["files"]},
                {"engine.py", "README.md"},
            )
            self.assertIn(
                "price * 3",
                "\n".join(item["patch"] for item in commit["commit"]["files"]),
            )
        finally:
            server.terminate()
            server.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
