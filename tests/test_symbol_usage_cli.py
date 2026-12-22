from __future__ import annotations

from pathlib import Path

import pytest

from codebase_atlas.cli import main
from codebase_atlas.indexer import scan


@pytest.fixture
def usage_index(tmp_path: Path) -> Path:
    project = tmp_path / "sample_project"
    project.mkdir()
    (project / "provider.py").write_text(
        "def resolve_item(value):\n    return value\n",
        encoding="utf-8",
    )
    (project / "consumer.py").write_text(
        "from provider import resolve_item\n"
        "\n"
        "def invoke(value):\n"
        "    return resolve_item(value)\n"
        "\n"
        "def keep_reference():\n"
        "    selected = resolve_item\n"
        "    return selected\n",
        encoding="utf-8",
    )
    atlas = tmp_path / "atlas"
    scan(project, atlas)
    return atlas


def test_symbol_usage_cli_reports_cross_file_calls_and_name_references(
    usage_index: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(
            [
                "symbol-usage",
                "provider.resolve_item",
                "--atlas",
                str(usage_index),
            ]
        )
        == 0
    )

    output = capsys.readouterr().out
    assert "定义位置：`provider.py:1`" in output
    assert "语言：Python" in output
    assert "consumer.py:4" in output
    assert "consumer.py:7" in output
    assert "resolve_item(value)" in output
    assert "selected = resolve_item" in output


def test_symbol_usage_cli_writes_markdown_and_reports_no_matches(
    usage_index: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output_path = tmp_path / "reports" / "resolve-item.md"
    assert (
        main(
            [
                "symbol-usage",
                "provider.resolve_item",
                "--atlas",
                str(usage_index),
                "--output",
                str(output_path),
            ]
        )
        == 0
    )

    capsys.readouterr()
    markdown = output_path.read_text(encoding="utf-8")
    assert "consumer.py:4" in markdown
    assert "consumer.py:7" in markdown
    assert "resolve_item(value)" in markdown

    assert (
        main(
            [
                "symbol-usage",
                "missing_symbol",
                "--atlas",
                str(usage_index),
            ]
        )
        == 0
    )
    assert "没有找到" in capsys.readouterr().out
