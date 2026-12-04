"""Exercise database maps through the installed Atlas CLI and explorer."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = {
    "sqlalchemy": ROOT / "examples/database_map/sqlalchemy",
    "django": ROOT / "examples/database_map/django_project",
}


def atlas_command() -> str:
    command = shutil.which("atlas") or shutil.which("codebase-atlas")
    if command is None:
        raise RuntimeError("Install Codebase Atlas before running this smoke script.")
    return command


def run_cli(command: str, *arguments: str | Path) -> str:
    result = subprocess.run(
        [command, *(str(argument) for argument in arguments)],
        check=True,
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    return result.stdout


def assert_relationship_source(
    project: Path,
    data: dict[str, object],
    index: dict[str, object] | None = None,
) -> None:
    models = data["models"]
    relationships = data["relationships"]
    assert isinstance(models, list) and models
    assert isinstance(relationships, list) and relationships

    customer = next(model for model in models if model["name"] == "Customer")
    order = next(model for model in models if model["name"] == "Order")
    assert customer["table"] == "customer_records"
    assert any(column["foreign_key"] for column in order["columns"])

    relation = next(
        item
        for item in relationships
        if item["resolved"] and item["from"] == order["id"]
    )
    source_path = project / relation["path"]
    lines = source_path.read_text(encoding="utf-8").splitlines()
    line_number = relation["lineno"]
    assert 1 <= line_number <= len(lines)
    declaration = "\n".join(lines[max(0, line_number - 1) : line_number + 3])
    assert "foreignkey" in declaration.lower() or "relationship" in declaration.lower()
    assert relation["to"] == customer["id"]
    if index is not None:
        symbols = index["symbols"]
        assert any(
            symbol["kind"] == "class"
            and symbol["path"] == relation["path"]
            and symbol["lineno"] <= line_number <= symbol["end_lineno"]
            and declaration.strip() in symbol["source"]
            for symbol in symbols
        )

    if project == PROJECTS["sqlalchemy"]:
        dynamic = next(item for item in relationships if item["dynamic"])
        assert not dynamic["resolved"] and dynamic["to"] is None


def open_explorer(
    command: str, atlas_dir: Path
) -> tuple[dict[str, object], dict[str, object]]:
    process = subprocess.Popen(
        [command, "serve", str(atlas_dir), "--host", "127.0.0.1", "--port", "0"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        cwd=ROOT,
    )
    try:
        assert process.stdout is not None
        startup = process.stdout.readline()
        match = re.search(r"http://127\.0\.0\.1:(\d+)", startup)
        assert match, f"Explorer did not report its local address: {startup!r}"
        base_url = f"http://127.0.0.1:{match.group(1)}"

        page = ""
        map_data: dict[str, object] | None = None
        index_data: dict[str, object] | None = None
        app_source = ""
        for _ in range(50):
            try:
                with urlopen(f"{base_url}/", timeout=1) as response:
                    page = response.read().decode("utf-8")
                with urlopen(f"{base_url}/database_map.json", timeout=1) as response:
                    map_data = json.loads(response.read())
                with urlopen(f"{base_url}/index.json", timeout=1) as response:
                    index_data = json.loads(response.read())
                with urlopen(f"{base_url}/app.js", timeout=1) as response:
                    app_source = response.read().decode("utf-8")
                break
            except (OSError, URLError):
                time.sleep(0.1)

        assert 'data-view="database"' in page and 'id="database-map"' in page
        assert map_data is not None and map_data["models"]
        assert index_data is not None
        assert "declaration.addEventListener('click'" in app_source
        assert "navigateToLocation(relation.path, relation.lineno || 1)" in app_source
        assert "navigateToLocation(edge.path, edge.lineno || 1)" in app_source
        return map_data, index_data
    finally:
        process.terminate()
        process.wait(timeout=5)


def main() -> int:
    command = atlas_command()
    with tempfile.TemporaryDirectory(
        prefix="database-map-smoke-", dir=ROOT
    ) as temporary:
        output_root = Path(temporary)
        for framework, project in PROJECTS.items():
            atlas_dir = output_root / f"{framework}-atlas"
            run_cli(command, "scan", project, "--out", atlas_dir)
            scan_map = json.loads(
                (atlas_dir / "database_map.json").read_text(encoding="utf-8")
            )
            assert_relationship_source(project, scan_map)

            json_export = output_root / f"{framework}.json"
            mermaid_export = output_root / f"{framework}.mmd"
            html_export = output_root / f"{framework}.html"
            run_cli(
                command,
                "database-map",
                project,
                "--format",
                "json",
                "--out",
                json_export,
            )
            run_cli(
                command,
                "database-map",
                project,
                "--format",
                "mermaid",
                "--out",
                mermaid_export,
            )
            run_cli(
                command,
                "database-map",
                project,
                "--format",
                "html",
                "--out",
                html_export,
            )
            assert_relationship_source(
                project, json.loads(json_export.read_text(encoding="utf-8"))
            )
            mermaid = mermaid_export.read_text(encoding="utf-8")
            standalone = html_export.read_text(encoding="utf-8")
            assert mermaid.startswith("flowchart LR") and "-->" in mermaid
            assert "<html" in standalone.lower() and "<style>" in standalone
            assert (
                "<script src=" not in standalone and 'href="https://' not in standalone
            )

            served_map, served_index = open_explorer(command, atlas_dir)
            assert_relationship_source(project, served_map, served_index)
            assert len(served_map["models"]) == len(scan_map["models"])
            print(f"Passed {framework} database-map CLI, exports, and explorer smoke.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
