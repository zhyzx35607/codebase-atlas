from __future__ import annotations

import json
from pathlib import Path

import pytest

from codebase_atlas.cli import main
from codebase_atlas.indexer import scan


def _project_with_changed_file(tmp_path: Path) -> tuple[Path, Path]:
    project = tmp_path / "project"
    project.mkdir()
    source = project / "module.py"
    source.write_text("def lookup():\n    return 'before'\n", encoding="utf-8")

    atlas = tmp_path / "atlas"
    scan(project, atlas)
    source.write_text("def lookup():\n    return 'after'\n", encoding="utf-8")
    return project, atlas


@pytest.mark.parametrize("index_file", [False, True])
def test_incremental_index_cli_json_summary_accepts_atlas_directory_or_index(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    index_file: bool,
) -> None:
    project, atlas = _project_with_changed_file(tmp_path)
    atlas_argument = atlas / "index.json" if index_file else atlas

    assert (
        main(
            [
                "incremental-index",
                str(project),
                "--atlas",
                str(atlas_argument),
                "--format",
                "json",
            ]
        )
        == 0
    )

    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out) == {
        "schema": "codebase-atlas.incremental-index.v1",
        "data": {
            "updated": 1,
            "skipped": 0,
            "failed": 0,
            "deleted": 0,
            "changed_files": ["module.py"],
            "failed_files": [],
            "deleted_files": [],
            "changed_file_details": [{"path": "module.py", "status": "modified"}],
        },
    }


def test_incremental_index_cli_defaults_to_compatible_text_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project, atlas = _project_with_changed_file(tmp_path)

    assert main(["incremental-index", str(project), "--atlas", str(atlas)]) == 0

    captured = capsys.readouterr()
    assert captured.err == ""
    assert (
        captured.out
        == "增量索引已更新：更新 1，跳过 0，失败 0，删除 0\n修改 module.py\n"
    )


def test_incremental_index_cli_help_describes_output_format(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as result:
        main(["incremental-index", "--help"])

    assert result.value.code == 0
    output = capsys.readouterr().out
    assert "--format {text,json}" in output
    assert "默认：text" in output
    assert "同步其中的删除" in output
