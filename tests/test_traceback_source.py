from __future__ import annotations

import re
import traceback
from pathlib import Path

import pytest

from atlas.traceback_source import analyze, render_markdown, render_terminal
from codebase_atlas.cli import main


def _write_stack(path: Path, *frame_lines: str) -> None:
    path.write_text(
        "Traceback (most recent call last):\n"
        + "\n".join(frame_lines)
        + "\nValueError: invalid value\n",
        encoding="utf-8",
    )


def test_traceback_terminal_keeps_frame_order_and_duplicates(
    tmp_path: Path, capsys
) -> None:
    source_root = tmp_path / "project"
    source_file = source_root / "pkg" / "task.py"
    source_file.parent.mkdir(parents=True)
    source_file.write_text(
        "def work():\n    first = 1\n    return first\nwork()\n",
        encoding="utf-8",
    )
    stack_file = tmp_path / "traceback.txt"
    _write_stack(
        stack_file,
        '  File "pkg/task.py", line 2, in work',
        '  File "pkg/task.py", line 4, in <module>',
    )

    assert main(["traceback", str(stack_file), "--source-root", str(source_root)]) == 0

    output = capsys.readouterr().out
    assert output.index('File "pkg/task.py", line 2') < output.index(
        'File "pkg/task.py", line 4'
    )
    assert output.count("源码：pkg/task.py") == 2
    assert "[2] [最终报错帧]" in output
    assert "> 2 |     first = 1" in output
    assert "> 4 | work()" in output


def test_traceback_does_not_read_missing_or_outside_source_paths(
    tmp_path: Path, capsys
) -> None:
    source_root = tmp_path / "project"
    source_root.mkdir()
    outside_source = tmp_path / "secret.py"
    outside_source.write_text("DO_NOT_SHOW_THIS_SECRET = True\n", encoding="utf-8")
    (source_root / "escape.py").symlink_to(outside_source)
    stack_file = tmp_path / "traceback.txt"
    _write_stack(
        stack_file,
        '  File "missing.py", line 1, in missing',
        '  File "../secret.py", line 1, in outside',
        '  File "escape.py", line 1, in symlink',
    )

    assert main(["traceback", str(stack_file), "--source-root", str(source_root)]) == 0

    output = capsys.readouterr().out
    assert "源码文件不存在或不是普通文件，未读取源码。" in output
    assert output.count("源码路径超出指定源码根目录，未读取源码。") == 2
    assert "DO_NOT_SHOW_THIS_SECRET" not in output
    assert 'File "escape.py", line 1, in symlink' in output
    assert "[3] [最终报错帧]" in output


def test_traceback_markdown_output_file_and_nonstandard_stack_notice(
    tmp_path: Path, capsys
) -> None:
    source_root = tmp_path / "project"
    source_root.mkdir()
    stack_file = tmp_path / "traceback.txt"
    stack_file.write_text("No Python traceback frame here.\n", encoding="utf-8")
    output_file = tmp_path / "reports" / "traceback.md"

    assert (
        main(
            [
                "traceback",
                str(stack_file),
                "--source-root",
                str(source_root),
                "--format",
                "markdown",
                "--output",
                str(output_file),
            ]
        )
        == 0
    )

    assert "已生成 traceback 源码导航报告" in capsys.readouterr().out
    markdown = output_file.read_text(encoding="utf-8")
    assert "# Traceback 源码导航" in markdown
    assert "未识别到标准 Python traceback 帧" in markdown


def test_traceback_help_is_chinese(capsys) -> None:
    with pytest.raises(SystemExit) as error:
        main(["traceback", "--help"])

    assert error.value.code == 0
    output = capsys.readouterr().out
    assert "堆栈文件" in output
    assert "允许读取源码的根目录" in output
    assert "terminal" in output and "markdown" in output


def test_traceback_reads_python_source_with_pep263_encoding(tmp_path: Path) -> None:
    source_root = tmp_path / "project"
    source_root.mkdir()
    source_file = source_root / "legacy.py"
    source_file.write_bytes('# coding: latin-1\nmessage = "café"\n'.encode("latin-1"))
    stack_file = tmp_path / "traceback.txt"
    _write_stack(stack_file, '  File "legacy.py", line 2, in <module>')

    report = analyze(stack_file, source_root)

    assert report["frames"][0]["status"] == "available"
    assert report["frames"][0]["excerpt"][-1]["text"] == 'message = "café"'


def test_traceback_ignores_frame_lines_without_standard_header(tmp_path: Path) -> None:
    source_root = tmp_path / "project"
    source_root.mkdir()
    (source_root / "task.py").write_text("work()\n", encoding="utf-8")
    stack_file = tmp_path / "traceback.txt"
    stack_file.write_text('  File "task.py", line 1, in work\n', encoding="utf-8")

    report = analyze(stack_file, source_root)

    assert report["frames"] == []
    assert "未识别到标准 Python traceback 帧" in render_terminal(report)


def test_traceback_preserves_large_duplicate_frame_sequences(tmp_path: Path) -> None:
    source_root = tmp_path / "project"
    source_root.mkdir()
    (source_root / "recursive.py").write_text("recurse()\n", encoding="utf-8")
    stack_file = tmp_path / "traceback.txt"
    repeated_frame = '  File "recursive.py", line 1, in recurse'
    _write_stack(stack_file, *(repeated_frame for _ in range(256)))

    report = analyze(stack_file, source_root)

    assert len(report["frames"]) == 256
    assert [frame["index"] for frame in report["frames"]] == list(range(1, 257))
    assert all(frame["raw"] == repeated_frame.strip() for frame in report["frames"])
    assert not any(frame["is_exception"] for frame in report["frames"][:-1])
    assert report["frames"][-1]["is_exception"] is True


def test_traceback_virtual_paths_are_not_opened(tmp_path: Path, monkeypatch) -> None:
    source_root = tmp_path / "project"
    source_root.mkdir()
    stack_file = tmp_path / "traceback.txt"
    _write_stack(
        stack_file, '  File "<frozen importlib._bootstrap>", line 1, in exec_module'
    )

    def unexpected_source_read(*_args):
        pytest.fail("virtual traceback paths must not be read")

    monkeypatch.setattr("atlas.traceback_source._safe_source", unexpected_source_read)

    report = analyze(stack_file, source_root)

    assert report["frames"][0]["status"] == "unavailable"
    assert report["frames"][0]["excerpt"] == []
    assert "虚拟文件" in report["frames"][0]["message"]


@pytest.mark.parametrize("target_kind", ["stack", "source", "symlink"])
def test_traceback_output_never_overwrites_existing_files(
    tmp_path: Path, capsys, target_kind: str
) -> None:
    source_root = tmp_path / "project"
    source_root.mkdir()
    source_file = source_root / "task.py"
    source_file.write_text("DO_NOT_OVERWRITE = True\n", encoding="utf-8")
    stack_file = tmp_path / "traceback.txt"
    _write_stack(stack_file, '  File "task.py", line 1, in <module>')
    original_stack = stack_file.read_bytes()
    original_source = source_file.read_bytes()
    output_file = {
        "stack": stack_file,
        "source": source_file,
        "symlink": tmp_path / "report-link.md",
    }[target_kind]
    if target_kind == "symlink":
        output_file.symlink_to(source_file)

    with pytest.raises(SystemExit) as error:
        main(
            [
                "traceback",
                str(stack_file),
                "--source-root",
                str(source_root),
                "--format",
                "markdown",
                "--output",
                str(output_file),
            ]
        )

    assert error.value.code == 2
    assert "报告文件已存在" in capsys.readouterr().err
    assert stack_file.read_bytes() == original_stack
    assert source_file.read_bytes() == original_source
    if target_kind == "symlink":
        assert output_file.is_symlink()


@pytest.mark.parametrize(
    ("stack_exists", "source_root_exists", "expected_message"),
    [
        (False, True, "无法读取 traceback 文件"),
        (True, False, "source-root 目录不存在或不是目录"),
    ],
)
def test_traceback_missing_inputs_have_chinese_errors(
    tmp_path: Path,
    capsys,
    stack_exists: bool,
    source_root_exists: bool,
    expected_message: str,
) -> None:
    source_root = tmp_path / "project"
    if source_root_exists:
        source_root.mkdir()
    stack_file = tmp_path / "traceback.txt"
    if stack_exists:
        _write_stack(stack_file)

    with pytest.raises(SystemExit) as error:
        main(
            [
                "traceback",
                str(stack_file),
                "--source-root",
                str(source_root),
            ]
        )

    assert error.value.code == 2
    assert expected_message in capsys.readouterr().err


def test_traceback_renderers_escape_backticks_and_terminal_controls() -> None:
    report = {
        "exception": "ValueError: bad `value` \x1b",
        "frames": [
            {
                "index": 1,
                "raw": '  File "odd`name.py", line 1, in work`',
                "display_path": "odd`name.py",
                "line": 1,
                "function": "work`",
                "is_exception": True,
                "status": "available",
                "message": None,
                "excerpt": [
                    {
                        "line": 1,
                        "text": 'print("`value`") \x1b',
                        "is_exception": True,
                    }
                ],
            }
        ],
    }

    terminal = render_terminal(report)
    markdown = render_markdown(report)

    assert "\x1b" not in terminal
    assert "\\x1b" in terminal
    assert "\x1b" not in markdown
    assert "\\x1b" in markdown
    assert "``" in markdown
    assert "```text" in markdown


@pytest.mark.parametrize("trailing_source_line", ["", "  \t "])
def test_traceback_renderers_preserve_trailing_source_whitespace(
    tmp_path: Path, trailing_source_line: str
) -> None:
    source_root = tmp_path / "project"
    source_root.mkdir()
    (source_root / "task.py").write_text(
        f"failure = True   \n{trailing_source_line}\n", encoding="utf-8"
    )
    stack_file = tmp_path / "traceback.txt"
    _write_stack(stack_file, '  File "task.py", line 1, in fail')

    report = analyze(stack_file, source_root, context=1)

    for renderer in (render_terminal, render_markdown):
        assert re.findall(r"^>?\s*(\d+) \| (.*)$", renderer(report), re.MULTILINE) == [
            ("1", "failure = True   "),
            ("2", trailing_source_line),
        ]


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_traceback_uses_python_physical_source_lines(
    tmp_path: Path, newline: str
) -> None:
    source_file = tmp_path / "task.py"
    message = "before\u2028\u2029\x85\v\f\x1c\x1d\x1eafter"
    source_lines = [
        f"message = {message!r}",
        "raise ValueError(message)",
        "after = True",
    ]
    source = newline.join(source_lines) + newline
    source_file.write_bytes(source.encode("utf-8"))
    with pytest.raises(ValueError) as captured:
        exec(compile(source, str(source_file), "exec"), {})
    stack_file = tmp_path / "traceback.txt"
    stack_file.write_text("".join(traceback.format_exception(captured.value)), "utf-8")

    report = analyze(stack_file, tmp_path, context=1)

    assert report["exception"] == "ValueError: before"
    frame = report["frames"][-1]
    assert frame["line"] == 2
    assert frame["status"] == "available"
    assert frame["excerpt"] == [
        {"line": number, "text": text, "is_exception": number == 2}
        for number, text in enumerate(source_lines, 1)
    ]


def test_traceback_ignores_frame_text_in_real_exception_body_and_notes(
    tmp_path: Path, monkeypatch
) -> None:
    source_file = tmp_path / "task.py"
    message = 'failure\n  File "decoy.py", line 1, in not_a_frame\ncontinued message'
    source = f"raise ValueError({message!r})\n"
    source_file.write_text(source, "utf-8")
    decoy_file = tmp_path / "decoy.py"
    decoy_file.write_text("DECOY_SOURCE_MUST_NOT_BE_READ = True\n", "utf-8")
    with pytest.raises(ValueError) as captured:
        exec(compile(source, str(source_file), "exec"), {})
    captured.value.__notes__ = ["diagnostic note after the real exception"]
    stack_file = tmp_path / "traceback.txt"
    stack_file.write_text("".join(traceback.format_exception(captured.value)), "utf-8")
    read_bytes = Path.read_bytes

    def guarded_read(path: Path) -> bytes:
        assert path != decoy_file, "exception body must not trigger source reads"
        return read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", guarded_read)

    report = analyze(stack_file, tmp_path)

    assert report["exception"] == "ValueError: failure"
    assert report["frames"][-1]["display_path"] == "task.py"
    assert report["frames"][-1]["is_exception"] is True
    assert all(frame["display_path"] != "decoy.py" for frame in report["frames"])


@pytest.mark.parametrize("cause_suffix", ["", " from cause"])
def test_traceback_preserves_real_chained_exception_frame_order(
    tmp_path: Path, cause_suffix: str
) -> None:
    source_file = tmp_path / "task.py"
    source = (
        "try:\n"
        "    raise ValueError('inner')\n"
        "except ValueError as cause:\n"
        f"    raise RuntimeError('outer'){cause_suffix}\n"
    )
    source_file.write_text(source, "utf-8")
    with pytest.raises(RuntimeError) as captured:
        exec(compile(source, str(source_file), "exec"), {})
    stack_file = tmp_path / "traceback.txt"
    stack_file.write_text("".join(traceback.format_exception(captured.value)), "utf-8")

    report = analyze(stack_file, tmp_path)

    assert report["exception"] == "RuntimeError: outer"
    assert [
        frame["line"]
        for frame in report["frames"]
        if frame["display_path"] == "task.py"
    ] == [2, 4]
    assert not any(frame["is_exception"] for frame in report["frames"][:-1])
    assert report["frames"][-1]["is_exception"] is True


@pytest.mark.parametrize(
    ("loop_target", "expected_message"),
    [
        ("stack", "无法解析 traceback 文件路径"),
        ("source_root", "无法解析 source-root 目录"),
    ],
)
def test_traceback_symlink_loop_inputs_have_chinese_errors(
    tmp_path: Path, capsys, loop_target: str, expected_message: str
) -> None:
    source_root = tmp_path / "project"
    source_root.mkdir()
    stack_file = tmp_path / "traceback.txt"
    _write_stack(stack_file)
    loop_path = stack_file if loop_target == "stack" else source_root
    if loop_target == "stack":
        loop_path.unlink()
    else:
        loop_path.rmdir()
    loop_path.symlink_to(loop_path.name)

    with pytest.raises(ValueError, match=expected_message):
        analyze(stack_file, source_root)
    with pytest.raises(SystemExit) as captured:
        main(["traceback", str(stack_file), "--source-root", str(source_root)])

    assert captured.value.code == 2
    error_output = capsys.readouterr().err
    assert expected_message in error_output
    assert "Traceback (most recent call last)" not in error_output
