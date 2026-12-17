from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from codebase_atlas.indexer import scan

_REPOSITORY = Path(__file__).resolve().parents[1]


def _query_project(tmp_path: Path) -> tuple[Path, Path]:
    project = tmp_path / "sample_project"
    package = project / "app"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "core.py").write_text(
        "def normalize_name(value):\n    return value.strip().lower()\n",
        encoding="utf-8",
    )
    (package / "service.py").write_text(
        "from app.core import normalize_name\n"
        "\n"
        "def prepare(value):\n"
        "    return normalize_name(value)\n",
        encoding="utf-8",
    )
    (package / "api.py").write_text(
        "from app.service import prepare\n"
        "\n"
        "def endpoint(value):\n"
        "    return prepare(value)\n",
        encoding="utf-8",
    )
    (package / "orphan.py").write_text(
        "def standalone():\n    return None\n", encoding="utf-8"
    )
    atlas = tmp_path / "custom_atlas"
    scan(project, atlas)
    return project, atlas


def _run_query(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "atlas", "change-impact-query", *arguments],
        cwd=_REPOSITORY,
        capture_output=True,
        text=True,
        check=False,
    )


def test_file_query_lists_direct_callers_and_affected_modules(tmp_path: Path) -> None:
    project, atlas = _query_project(tmp_path)

    result = _run_query(
        "--repo",
        str(project),
        "--file",
        "app/core.py",
        "--atlas",
        str(atlas),
    )

    assert result.returncode == 0, result.stderr
    assert "app/core.py" in result.stdout
    assert "app.service.prepare" in result.stdout
    assert "app/service.py:4" in result.stdout
    assert "app.service" in result.stdout
    assert "app.api" in result.stdout


def test_symbol_query_writes_markdown_report(tmp_path: Path) -> None:
    project, atlas = _query_project(tmp_path)
    markdown_path = tmp_path / "reports" / "change-impact.md"

    result = _run_query(
        "--repo",
        str(project),
        "--symbol",
        "normalize_name",
        "--atlas",
        str(atlas),
        "--markdown",
        str(markdown_path),
    )

    assert result.returncode == 0, result.stderr
    assert "normalize_name" in result.stdout
    assert "app.service.prepare" in result.stdout
    markdown = markdown_path.read_text(encoding="utf-8")
    assert markdown.startswith("# ")
    assert "normalize_name" in markdown
    assert "app/service.py:4" in markdown
    assert "app.api" in markdown


def test_file_query_reports_when_there_are_no_callers(tmp_path: Path) -> None:
    project, atlas = _query_project(tmp_path)

    result = _run_query(
        "--repo",
        str(project),
        "--file",
        "app/orphan.py",
        "--atlas",
        str(atlas),
    )

    assert result.returncode == 0, result.stderr
    assert "app/orphan.py" in result.stdout
    assert "调用" in result.stdout
    assert any(
        message in result.stdout
        for message in ("暂无", "没有", "未发现", "未找到", "无")
    )
