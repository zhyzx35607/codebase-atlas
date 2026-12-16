from __future__ import annotations

from pathlib import Path

import pytest

from codebase_atlas.cli import main
from codebase_atlas.indexer import scan


def test_symbol_impact_cli_uses_project_index_and_writes_markdown(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "sample_project"
    project.mkdir()
    (project / "logic.py").write_text(
        "def leaf(value):\n"
        "    return value\n"
        "\n"
        "def center(value):\n"
        "    calculated = leaf(value)\n"
        "    return external_service(calculated)\n"
        "\n"
        "def caller(value):\n"
        "    return center(value)\n",
        encoding="utf-8",
    )
    scan(project, project / ".atlas")

    def fail_if_reindexed(*args: object, **kwargs: object) -> None:
        pytest.fail("symbol-impact must reuse the existing project index")

    monkeypatch.setattr("codebase_atlas.cli.scan", fail_if_reindexed)
    markdown_path = tmp_path / "reports" / "symbol-impact.md"

    assert (
        main(
            [
                "symbol-impact",
                str(project),
                "--symbol",
                "center",
                "--depth",
                "1",
                "--markdown",
                str(markdown_path),
            ]
        )
        == 0
    )

    text = capsys.readouterr().out
    assert "调用者：" in text and "logic.caller" in text
    assert "被调用者：" in text and "logic.leaf" in text
    assert "未解析引用：" in text and "external_service" in text

    markdown = markdown_path.read_text(encoding="utf-8")
    assert "# 符号影响报告" in markdown
    assert "logic.caller" in markdown
    assert "logic.leaf" in markdown
    assert "external_service" in markdown


def test_symbol_impact_help_is_in_simplified_chinese(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["symbol-impact", "--help"])

    assert exit_info.value.code == 0
    help_text = capsys.readouterr().out
    assert "用法：" in help_text
    assert "项目目录" in help_text
    assert "不会重新索引" in help_text
