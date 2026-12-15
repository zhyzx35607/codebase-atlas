import json
import tempfile
import unittest
from pathlib import Path

from codebase_atlas.indexer import incremental_index, index_project, scan


class ScanTest(unittest.TestCase):
    def test_indexes_definitions_imported_calls_and_heuristic_method_calls(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            project = Path(temporary_directory) / "sample"
            package = project / "pkg"
            package.mkdir(parents=True)
            (package / "__init__.py").write_text("", encoding="utf-8")
            (package / "helpers.py").write_text(
                "def run_task():\n    return 1\n",
                encoding="utf-8",
            )
            (package / "cli.py").write_text(
                "from .helpers import run_task\n"
                "def main():\n"
                "    run_task()\n"
                "    missing_target()\n"
                "    Worker().cleanup()\n"
                "class Worker:\n"
                "    def execute(self):\n"
                "        self.cleanup()\n"
                "    def cleanup(self):\n"
                "        return None\n",
                encoding="utf-8",
            )

            output = Path(temporary_directory) / "atlas"
            index = scan(project, output)
            serialized = json.loads((output / "index.json").read_text(encoding="utf-8"))
            source_root = (output / "source_root.txt").read_text(encoding="utf-8")

        self.assertEqual(serialized["source_root"], "../sample")
        self.assertEqual(source_root, "../sample\n")
        symbols = {symbol["qualname"]: symbol for symbol in index["symbols"]}
        self.assertIn("main", symbols)
        self.assertIn("Worker.execute", symbols)
        references = {
            reference["target"]: reference for reference in serialized["references"]
        }
        self.assertEqual(references["run_task"]["to"], symbols["run_task"]["id"])
        self.assertEqual(references["run_task"]["confidence"], "static")
        self.assertFalse(references["missing_target"]["resolved"])
        self.assertEqual(references["Worker.cleanup"]["confidence"], "heuristic")
        self.assertEqual(
            references["Worker.cleanup"]["to"], symbols["Worker.cleanup"]["id"]
        )
        self.assertEqual(references["self.cleanup"]["confidence"], "heuristic")
        self.assertEqual(
            references["self.cleanup"]["to"], symbols["Worker.cleanup"]["id"]
        )

    def test_indexes_import_edges_and_keeps_syntax_errors_visible(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            project = Path(temporary_directory) / "sample"
            project.mkdir()
            (project / "consumer.py").write_text("import provider\n", encoding="utf-8")
            (project / "provider.py").write_text(
                "def provide():\n    pass\n", encoding="utf-8"
            )
            (project / "broken.py").write_text("def broken(:\n", encoding="utf-8")

            index = scan(project, Path(temporary_directory) / "atlas")

        consumer = next(
            module for module in index["modules"] if module["name"] == "consumer"
        )
        self.assertEqual(consumer["imports"][0]["target"], "provider")
        self.assertTrue(consumer["imports"][0]["resolved"])
        broken = next(
            module for module in index["modules"] if module["name"] == "broken"
        )
        self.assertIn("SyntaxError", broken["error"])


class IncrementalIndexTest(unittest.TestCase):
    def test_reresolves_unchanged_callers_after_dependency_changes(self) -> None:
        for change in ("move", "delete", "rename", "line_shift"):
            with (
                self.subTest(change=change),
                tempfile.TemporaryDirectory() as temporary,
            ):
                project = Path(temporary) / "sample"
                project.mkdir()
                provider = project / "provider.py"
                provider.write_text("def target():\n    return 1\n", encoding="utf-8")
                (project / "consumer.py").write_text(
                    "from provider import target\ndef caller():\n    return target()\n",
                    encoding="utf-8",
                )
                output = Path(temporary) / "atlas"
                scan(project, output)

                if change == "move":
                    provider.rename(project / "moved.py")
                elif change == "delete":
                    provider.unlink()
                elif change == "rename":
                    provider.write_text(
                        "def replacement():\n    return 1\n", encoding="utf-8"
                    )
                else:
                    provider.write_text(
                        "\n\ndef target():\n    return 1\n", encoding="utf-8"
                    )

                for _ in range(2):
                    updated = incremental_index(project, output)
                    full = index_project(project)
                    self.assertEqual(updated["symbols"], full["symbols"])
                    self.assertEqual(updated["references"], full["references"])
                    consumer = next(
                        module
                        for module in updated["modules"]
                        if module["name"] == "consumer"
                    )
                    full_consumer = next(
                        module
                        for module in full["modules"]
                        if module["name"] == "consumer"
                    )
                    self.assertEqual(consumer["imports"], full_consumer["imports"])

    def test_preserves_shadowing_and_unresolved_config_reads_across_updates(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "sample"
            project.mkdir()
            provider = project / "provider.py"
            source = "def target():\n    return 1\n"
            provider.write_text(source, encoding="utf-8")
            (project / "consumer.py").write_text(
                "from provider import target, SETTING\n"
                "def caller(target):\n    return target(), SETTING\n",
                encoding="utf-8",
            )
            output = Path(temporary) / "atlas"
            scan(project, output)

            for contents in (source, source + "SETTING = 1\n", source):
                provider.write_text(contents, encoding="utf-8")
                updated = incremental_index(project, output)
                full = index_project(project)
                self.assertEqual(updated["references"], full["references"])

    def test_upgrades_cached_modules_without_source_references(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "sample"
            project.mkdir()
            (project / "provider.py").write_text(
                "def target():\n    return 1\n", encoding="utf-8"
            )
            (project / "consumer.py").write_text(
                "from provider import target\n"
                "def caller(target):\n    return target()\n",
                encoding="utf-8",
            )
            output = Path(temporary) / "atlas"
            legacy = scan(project, output)
            for module in legacy["modules"]:
                module.pop("source_references", None)
            (output / "index.json").write_text(json.dumps(legacy), encoding="utf-8")

            updated = incremental_index(project, output)
            self.assertEqual(
                updated["references"], index_project(project)["references"]
            )
            self.assertEqual(updated["incremental"]["updated"], 2)
            repeated = incremental_index(project, output)
            self.assertEqual(repeated["incremental"]["skipped"], 2)
            self.assertEqual(repeated["references"], updated["references"])


if __name__ == "__main__":
    unittest.main()
