from __future__ import annotations

import pytest

from codebase_atlas import cli, server


def test_cli_invalid_choice_error_is_chinese(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as error:
        cli.main(["routes", "project", "--format", "bogus"])

    output = capsys.readouterr().err
    assert error.value.code == 2
    assert "用法：" in output
    assert "参数 --format 的值无效：'bogus'" in output
    assert "可选值：table, json, markdown, html" in output
    assert "error:" not in output
    assert "invalid choice" not in output


def test_cli_missing_required_argument_error_is_chinese(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as error:
        cli.main(["scan"])

    output = capsys.readouterr().err
    assert error.value.code == 2
    assert "缺少必填参数：project" in output
    assert "the following arguments are required" not in output


def test_serve_missing_required_argument_error_is_chinese(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as error:
        server.main([])

    output = capsys.readouterr().err
    assert error.value.code == 2
    assert "用法：" in output
    assert "缺少必填参数：atlas" in output
    assert "error:" not in output
