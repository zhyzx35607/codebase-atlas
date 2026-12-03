import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from atlas.config_explorer.__main__ import main


class ConfigurationExplorerTest(unittest.TestCase):
    def test_scan_embeds_supported_definitions_reads_and_masks_values(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            project = Path(temporary_directory) / "sample"
            (project / "config").mkdir(parents=True)
            (project / "src").mkdir()
            (project / ".env.example").write_text(
                "# Local database URL\nDATABASE_URL=sqlite:///./service.db\n"
                "API_TOKEN=do-not-export-example-token\n",
                encoding="utf-8",
            )
            (project / "src" / "settings.py").write_text(
                "import os as operating_system\n"
                "from os import environ as env, getenv as read_env\n"
                "DATABASE_URL = read_env('DATABASE_URL', 'sqlite:///./service.db')\n"
                "API_TOKEN = env.get('API_TOKEN', 'do-not-export-example-token')\n"
                "CACHE_DIR = operating_system.environ['CACHE_DIR']\n",
                encoding="utf-8",
            )
            (project / "src" / "worker.ts").write_text(
                "const url = process.env?.DATABASE_URL;\n"
                "const token = process.env['API_TOKEN'];\n"
                "// process.env.IGNORED_COMMENT\n"
                "const text = 'process.env.IGNORED_STRING';\n",
                encoding="utf-8",
            )
            (project / "config" / "defaults.yaml").write_text(
                "# Used by local deployments\nDATABASE_URL: sqlite:///./service.db\n",
                encoding="utf-8",
            )
            (project / "config" / "settings.toml").write_text(
                "CACHE_DIR = './cache'\n",
                encoding="utf-8",
            )
            output = Path(temporary_directory) / "atlas-config.html"

            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["scan", str(project), "--html", str(output)]), 0)

            page = output.read_text(encoding="utf-8")
            payload = page.split("window.ATLAS_INDEX=", 1)[1].split(";</script>", 1)[0]
            index = json.loads(payload)

        configurations = {item["name"]: item for item in index["configurations"]}
        database = configurations["DATABASE_URL"]
        self.assertEqual(
            {item["kind"] for item in database["definitions"]},
            {"example", "default", "YAML"},
        )
        self.assertEqual(
            {item["language"] for item in database["uses"]}, {"Python", "TypeScript"}
        )
        self.assertEqual(configurations["CACHE_DIR"]["definitions"][0]["kind"], "TOML")
        self.assertEqual(
            configurations["API_TOKEN"]["definitions"][0]["default"], "<redacted>"
        )
        self.assertEqual(
            configurations["API_TOKEN"]["definitions"][1]["default"], "<redacted>"
        )
        self.assertNotIn("do-not-export-example-token", page)
        self.assertNotIn("IGNORED_COMMENT", json.dumps(index))
        self.assertNotIn("IGNORED_STRING", json.dumps(index))
        self.assertEqual(index["default_view"], "configuration")
        self.assertNotIn('<link rel="stylesheet" href="styles.css">', page)
        self.assertNotIn('<script src="app.js" defer></script>', page)


if __name__ == "__main__":
    unittest.main()
