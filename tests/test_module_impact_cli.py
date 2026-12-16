from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _create_project(root: Path) -> None:
    package = root / "app"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "target.py").write_text(
        "def fetch(item_id):\n    return item_id\n", encoding="utf-8"
    )
    (package / "importer.py").write_text("import app.target\n", encoding="utf-8")
    (package / "caller.py").write_text(
        "from app.target import fetch\n"
        "\n"
        "def handle(item_id):\n"
        "    return fetch(item_id)\n",
        encoding="utf-8",
    )
    (package / "lonely.py").write_text(
        "def standalone():\n    return None\n", encoding="utf-8"
    )


def _run(project: Path, module: str, *options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "module-impact",
            str(project),
            module,
            *options,
        ],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=False,
    )


def test_module_impact_accepts_module_id_and_file_path_with_direct_locations(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)

    by_path = _run(project, "./app\\target.py")
    by_id = _run(project, "app.target")

    assert by_path.returncode == 0, by_path.stderr
    assert by_id.returncode == 0, by_id.stderr
    assert "app.target" in by_path.stdout
    assert "app.target" in by_id.stdout
    assert "app.importer" in by_path.stdout
    assert "app.caller" in by_path.stdout
    assert "app/importer.py:1" in by_path.stdout
    assert "app/caller.py:1" in by_path.stdout
    assert "app/caller.py:4" in by_path.stdout


def test_module_impact_writes_markdown_and_reports_empty_dependents(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)
    output = tmp_path / "reports" / "module-impact.md"

    markdown_result = _run(
        project, "app.target", "--format", "markdown", "--out", str(output)
    )
    assert markdown_result.returncode == 0, markdown_result.stderr
    markdown = output.read_text(encoding="utf-8")
    assert markdown.startswith("# ")
    assert "app.target" in markdown
    assert "app.caller" in markdown
    assert "app/caller.py:4" in markdown

    empty_result = _run(project, "app.lonely")
    assert empty_result.returncode == 0, empty_result.stderr
    assert "app.lonely" in empty_result.stdout
    assert "app.importer" not in empty_result.stdout
    assert "app.caller" not in empty_result.stdout
    assert any(marker in empty_result.stdout for marker in ("暂无", "没有", "无已解析"))


def test_module_impact_missing_selector_suggests_indexed_module(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)

    result = _run(project, "app.targt")

    assert result.returncode != 0
    assert "app.targt" in result.stderr
    assert "app.target" in result.stderr
    assert "module id" in result.stderr
    assert "项目相对路径" in result.stderr
