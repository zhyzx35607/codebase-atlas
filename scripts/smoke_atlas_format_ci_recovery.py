"""Verify traceback formatting through the public Atlas CLI."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
SOURCE_NAME = "ci_recovery.py"
SOURCE = (
    "def recover_ci_failure():\n"
    '    raise RuntimeError("format recovery")\n'
    "\n"
    "recover_ci_failure()\n"
)


def _environment() -> dict[str, str]:
    environment = os.environ.copy()
    source_paths = [str(REPOSITORY), str(REPOSITORY / "src")]
    existing_pythonpath = environment.get("PYTHONPATH")
    if existing_pythonpath:
        source_paths.append(existing_pythonpath)
    environment["PYTHONPATH"] = os.pathsep.join(source_paths)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"
    return environment


def _run(
    command: list[str], *, cwd: Path, expected_returncode: int
) -> subprocess.CompletedProcess[str]:
    rendered = shlex.join(command)
    print(f"$ {rendered}", flush=True)
    result = subprocess.run(
        command,
        cwd=cwd,
        env=_environment(),
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    print(f"stdout:\n{result.stdout}", flush=True)
    print(f"stderr:\n{result.stderr}", flush=True)
    print(f"exit code: {result.returncode}", flush=True)
    if result.returncode != expected_returncode:
        raise AssertionError(
            f"命令返回码错误，期望 {expected_returncode}，实际 {result.returncode}：{rendered}"
        )
    return result


def _assert_terminal_output(
    output: str,
    *,
    source_file: Path,
    source_name: str,
    exception_line: int,
    call_line: int,
) -> None:
    assert "Traceback 源码导航" in output, output
    assert f'[1] File "{source_file}", line {call_line}, in <module>' in output, output
    assert (
        f'[2] [最终报错帧] File "{source_file}", line '
        f"{exception_line}, in recover_ci_failure" in output
    ), output
    assert f"源码：{source_name}:{call_line}" in output, output
    assert f"源码：{source_name}:{exception_line}" in output, output
    assert "recover_ci_failure" in output, output
    assert 'raise RuntimeError("format recovery")' in output, output
    assert f'> {exception_line} |     raise RuntimeError("format recovery")' in output


def _assert_markdown_output(
    output: str,
    *,
    source_file: Path,
    source_name: str,
    exception_line: int,
    call_line: int,
) -> None:
    assert "# Traceback 源码导航" in output, output
    assert f"## 1. `{source_name}:{call_line} in <module>`" in output, output
    assert (
        f"## 2. [最终报错帧] `{source_name}:{exception_line} in "
        "recover_ci_failure`" in output
    ), output
    assert (
        f'File "{source_file}", line {exception_line}, in recover_ci_failure' in output
    )
    assert "recover_ci_failure" in output, output
    assert 'raise RuntimeError("format recovery")' in output, output
    assert '|     raise RuntimeError("format recovery")' in output


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-format-ci-recovery-") as temporary:
        project = Path(temporary)
        source_file = project / SOURCE_NAME
        source_file.write_text(SOURCE, encoding="utf-8")
        source_lines = SOURCE.splitlines()
        exception_line = (
            source_lines.index('    raise RuntimeError("format recovery")') + 1
        )
        call_line = source_lines.index("recover_ci_failure()") + 1
        stack_file = project / "traceback.txt"

        fixture = _run(
            [sys.executable, str(source_file)],
            cwd=project,
            expected_returncode=1,
        )
        if not fixture.stderr.startswith("Traceback (most recent call last):"):
            raise AssertionError(
                f"fixture 没有输出标准 Python traceback：\n{fixture.stderr}"
            )
        stack_file.write_text(fixture.stderr, encoding="utf-8")

        terminal = _run(
            [
                sys.executable,
                "-m",
                "atlas",
                "traceback",
                str(stack_file),
                "--source-root",
                str(project),
                "--format",
                "terminal",
            ],
            cwd=REPOSITORY,
            expected_returncode=0,
        )
        _assert_terminal_output(
            terminal.stdout,
            source_file=source_file,
            source_name=SOURCE_NAME,
            exception_line=exception_line,
            call_line=call_line,
        )

        markdown_file = project / "reports" / "traceback.md"
        markdown = _run(
            [
                sys.executable,
                "-m",
                "atlas",
                "traceback",
                str(stack_file),
                "--source-root",
                str(project),
                "--format",
                "markdown",
                "--output",
                str(markdown_file),
            ],
            cwd=REPOSITORY,
            expected_returncode=0,
        )
        if not markdown_file.is_file():
            raise AssertionError(f"Markdown 报告未生成：{markdown_file}")
        _assert_markdown_output(
            markdown_file.read_text(encoding="utf-8"),
            source_file=source_file,
            source_name=SOURCE_NAME,
            exception_line=exception_line,
            call_line=call_line,
        )
        if f"已生成 traceback 源码导航报告：{markdown_file}" not in markdown.stdout:
            raise AssertionError(f"Markdown 生成提示不准确：\n{markdown.stdout}")

        original = b"preserve this report\n"
        markdown_file.write_bytes(original)
        existing = _run(
            [
                sys.executable,
                "-m",
                "atlas",
                "traceback",
                str(stack_file),
                "--source-root",
                str(project),
                "--format",
                "markdown",
                "--output",
                str(markdown_file),
            ],
            cwd=REPOSITORY,
            expected_returncode=2,
        )
        if "报告文件已存在" not in existing.stderr:
            raise AssertionError(f"已存在报告文件的错误提示缺失：\n{existing.stderr}")
        if markdown_file.read_bytes() != original:
            raise AssertionError("已有 Markdown 报告被覆盖")

    print(
        "Atlas traceback 格式 CI 恢复冒烟检查通过："
        f"{SOURCE_NAME}:{exception_line} 已在 terminal 和 Markdown 报告中定位。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
