from __future__ import annotations

from pathlib import Path

import pytest

from codebase_atlas.cli import main


def _project(tmp_path: Path) -> Path:
    project = tmp_path / "project"
    project.mkdir()
    (project / "pricing.py").write_text(
        "def target(value):\n    return value\n",
        encoding="utf-8",
    )
    (project / "checkout.py").write_text(
        "from pricing import target\n"
        "\n"
        "def direct_caller(value):\n"
        "    return target(value)\n"
        "\n"
        "def upstream_caller(value):\n"
        "    return direct_caller(value)\n",
        encoding="utf-8",
    )
    return project


def test_direct_callers_cli_only_prints_direct_callers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = _project(tmp_path)

    status = main(
        [
            "direct-callers",
            str(project),
            "--symbol",
            "pricing.target",
        ]
    )

    captured = capsys.readouterr()
    assert status == 0
    assert "函数调用者：pricing.target" in captured.out
    assert "direct_caller" in captured.out
    assert "upstream_caller" not in captured.out
    assert "target(value)" in captured.out
    assert "展开深度：1" in captured.out
    assert "动态属性调用、星号导入等形式可能无法识别" in captured.out
    assert "零结果不代表无人调用" in captured.out


def test_direct_callers_cli_reuses_existing_atlas_index(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = _project(tmp_path)
    atlas = tmp_path / "atlas"

    assert main(["scan", str(project), "--out", str(atlas)]) == 0
    capsys.readouterr()

    status = main(
        [
            "direct-callers",
            str(project),
            "--symbol",
            "pricing.target",
            "--atlas",
            str(atlas),
        ]
    )

    captured = capsys.readouterr()
    assert status == 0
    assert "direct_caller" in captured.out
    assert "upstream_caller" not in captured.out


def test_direct_callers_help_is_in_simplified_chinese(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as error:
        main(["direct-callers", "--help"])

    assert error.value.code == 0
    output = capsys.readouterr().out
    assert "查找 Python 函数的直接调用者" in output
    assert "零结果不代表无人调用" in output


def test_direct_callers_requires_module_qualified_top_level_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = _project(tmp_path)

    with pytest.raises(SystemExit) as error:
        main(["direct-callers", str(project), "--symbol", "target"])

    assert error.value.code == 2
    assert "--symbol 必须使用模块限定名" in capsys.readouterr().err


def test_direct_callers_zero_results_are_not_claimed_as_no_calls(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = _project(tmp_path)
    (project / "unused.py").write_text(
        "def target():\n    return None\n", encoding="utf-8"
    )

    status = main(
        [
            "direct-callers",
            str(project),
            "--symbol",
            "unused.target",
        ]
    )

    captured = capsys.readouterr()
    assert status == 0
    assert "未发现可静态解析的调用者。" in captured.out
    assert "零结果不代表无人调用" in captured.out
