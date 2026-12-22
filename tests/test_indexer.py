import json
import tempfile
import unittest
from pathlib import Path

from codebase_atlas.indexer import parse_rust_module, scan


class ScanTest(unittest.TestCase):
    def test_rust_import_line_uses_use_keyword_after_blank_lines(self) -> None:
        module = parse_rust_module(
            Path("src/main.rs"),
            "sample.main",
            "sample",
            b"mod pricing;\n\nuse crate::pricing::score_items;\n",
        )

        self.assertEqual(
            module["imports"][0],
            {
                "module": "sample.pricing",
                "name": "score_items",
                "alias": "score_items",
                "line": 3,
                "scope": None,
                "statement": "from",
                "level": 0,
                "language": "rust",
            },
        )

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


if __name__ == "__main__":
    unittest.main()
