"""端到端检查 Atlas 增量索引和受影响符号查询。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _cli_command() -> list[str]:
    """Resolve an installed official CLI, with the source-tree module as fallback."""

    for executable in ("codebase-atlas", "atlas"):
        path = shutil.which(executable)
        if path:
            return [path]
    return [sys.executable, "-m", "codebase_atlas"]


def _environment() -> dict[str, str]:
    environment = os.environ.copy()
    source = str(REPOSITORY / "src")
    current = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = os.pathsep.join(
        item for item in (source, current) if item
    )
    return environment


def _run(command: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=cwd,
        env=_environment(),
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        rendered = " ".join(command)
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{rendered}\n"
            f"stdout:\n{result.stdout}\n"
            f"stderr:\n{result.stderr}"
        )
    return result


def _git(project: Path, *arguments: str) -> None:
    _run(["git", *arguments], cwd=project)


def _write_fixture(project: Path) -> None:
    # Keep the generated Atlas directory out of Git status so the affected
    # report reflects the source edit rather than its own derived artifacts.
    (project / ".gitignore").write_text(".atlas/\n", encoding="utf-8")
    (project / "app.py").write_text(
        "def helper(value):\n"
        "    return value + 1\n"
        "\n"
        "def public(value):\n"
        "    return helper(value)\n",
        encoding="utf-8",
    )
    (project / "consumer.py").write_text(
        "from app import public\n\ndef consume(value):\n    return public(value)\n",
        encoding="utf-8",
    )


def _initialise_git(project: Path) -> None:
    _git(project, "init", "-q")
    _git(project, "config", "user.email", "atlas-smoke@example.invalid")
    _git(project, "config", "user.name", "Atlas smoke test")
    _git(project, "add", ".gitignore", "app.py", "consumer.py")
    # The baseline is isolated inside the temporary repository so Git can report
    # the working-tree edit to the incremental indexer.
    _git(project, "commit", "-qm", "initial fixture")


def _read_index(atlas: Path) -> dict[str, object]:
    return json.loads((atlas / "index.json").read_text(encoding="utf-8"))


def _assert_updated_source(atlas: Path) -> None:
    index = _read_index(atlas)
    symbols = index.get("symbols", [])
    helper = next(
        (
            symbol
            for symbol in symbols
            if symbol.get("path") == "app.py" and symbol.get("qualname") == "helper"
        ),
        None,
    )
    if helper is None or "return value + 2" not in str(helper.get("source", "")):
        raise AssertionError("增量索引没有写入 app.py 中 helper 的最新源码")


def _assert_affected_output(result: subprocess.CompletedProcess[str]) -> None:
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise AssertionError(
            f"affected --format json 未输出有效 JSON：{result.stdout!r}"
        ) from error

    changed_files = report.get("changed_files", [])
    if not any(item.get("path") == "app.py" for item in changed_files):
        raise AssertionError(f"affected 输出没有报告 app.py 改动：{report!r}")

    symbols = report.get("symbols", [])
    helper = next(
        (
            symbol
            for symbol in symbols
            if symbol.get("qualname") == "helper" and symbol.get("path") == "app.py"
        ),
        None,
    )
    if helper is None:
        raise AssertionError(f"affected 输出没有定位 app.py 中的 helper：{report!r}")
    line = helper.get("lineno", helper.get("line"))
    if line != 1:
        raise AssertionError(f"helper 的源码行应为 1，实际为 {line!r}：{report!r}")


def main() -> int:
    command = _cli_command()
    with tempfile.TemporaryDirectory(prefix="atlas-incremental-") as temporary:
        project = Path(temporary) / "project"
        project.mkdir()
        _write_fixture(project)
        _initialise_git(project)

        atlas = project / ".atlas"
        _run(
            command + ["scan", str(project), "--out", str(atlas)],
            cwd=REPOSITORY,
        )
        if not (atlas / "index.json").is_file():
            raise AssertionError("scan 没有生成 .atlas/index.json")

        source = project / "app.py"
        source.write_text(
            source.read_text(encoding="utf-8").replace(
                "return value + 1", "return value + 2"
            ),
            encoding="utf-8",
        )
        _run(
            command + ["incremental-index", str(project), "--atlas", str(atlas)],
            cwd=REPOSITORY,
        )
        _assert_updated_source(atlas)

        affected = _run(
            command
            + ["affected", str(project), "--atlas", str(atlas), "--format", "json"],
            cwd=REPOSITORY,
        )
        _assert_affected_output(affected)

    print("增量索引冒烟通过：真实 Git 工作区已更新，并定位到 app.py:1 的 helper 符号。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
