"""End-to-end checks for the indexed TODO browser workflow."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path


def _run_atlas(
    *arguments: str | Path, env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "codebase_atlas",
            *(str(argument) for argument in arguments),
        ],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )


def test_todo_browser_filters_indexed_comments_and_exports_linkable_reports(
    tmp_path: Path,
) -> None:
    project = tmp_path / "shop"
    package = project / "pkg"
    package.mkdir(parents=True)
    source = (
        'message = "TODO: this string is not a code comment"\n'
        "# TODO: add an order retry policy.\n"
        "# FIXME: release the inventory lock after errors.\n"
        "# HACK: preserve inventory order for legacy clients.\n"
        "def load_inventory():\n"
        "    return []\n"
    )
    source_path = package / "catalog.py"
    source_path.write_text(source, encoding="utf-8")
    atlas_path = tmp_path / "atlas"
    markdown_path = tmp_path / "todo-list.md"
    html_path = tmp_path / "todo-list.html"

    environment = os.environ.copy()
    source_root = str(Path(__file__).resolve().parents[1] / "src")
    environment["PYTHONPATH"] = os.pathsep.join(
        part for part in (source_root, environment.get("PYTHONPATH", "")) if part
    )

    _run_atlas("scan", project, "--out", atlas_path, env=environment)
    # This file is deliberately absent from the saved Atlas index. The TODO
    # browser should use its indexed source inventory instead of a fresh walk.
    (package / "new.py").write_text(
        "# FIXME: inventory note added after indexing.\n", encoding="utf-8"
    )
    result = _run_atlas(
        "todo-browser",
        project,
        "--atlas",
        atlas_path,
        "--tag",
        "FIXME",
        "--path",
        "pkg",
        "--keyword",
        "inventory",
        "--format",
        "json",
        "--markdown",
        markdown_path,
        "--html",
        html_path,
        env=environment,
    )

    report = json.loads(result.stdout)
    items = report["items"]
    assert len(items) == 1
    item = items[0]
    assert (item["source_path"], item["lineno"], item["marker"]) == (
        "pkg/catalog.py",
        3,
        "FIXME",
    )
    assert "release the inventory lock" in item["text"]
    assert all("TODO: this string" not in item["text"] for item in items)
    assert "new.py" not in json.dumps(report)
    assert item["context_start"] <= item["lineno"]
    assert "def load_inventory" in item["context"]

    markdown = markdown_path.read_text(encoding="utf-8")
    assert "pkg/catalog.py:3" in markdown
    assert "FIXME" in markdown and "release the inventory lock" in markdown
    assert "](pkg/catalog.py#L3)" in markdown
    assert "def load_inventory" in markdown
    assert "new.py" not in markdown

    html = html_path.read_text(encoding="utf-8")
    assert "pkg/catalog.py:3" in html
    assert "release the inventory lock" in html
    assert 'href="#source-' in html
    assert html.count("<tr data-todo-row") == 1
    assert "new.py" not in html

    index = json.loads((atlas_path / "index.json").read_text(encoding="utf-8"))
    assert "sources" not in index["todos"]
    indexed_todos = index["todos"]["items"]
    assert [(entry["source_path"], entry["lineno"]) for entry in indexed_todos] == [
        ("pkg/catalog.py", 2),
        ("pkg/catalog.py", 3),
        ("pkg/catalog.py", 4),
    ]

    all_html_path = tmp_path / "all-todos.html"
    _run_atlas(
        "todo-browser",
        project,
        "--atlas",
        atlas_path,
        "--html",
        all_html_path,
        env=environment,
    )
    all_html = all_html_path.read_text(encoding="utf-8")
    assert re.findall(r'data-index="\d+"', all_html) == [
        'data-index="0"',
        'data-index="1"',
        'data-index="2"',
    ]
