"""用真实 CLI 验证增量刷新后符号搜索结果同步变化。"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPOSITORY = Path(__file__).resolve().parents[1]


def _cli_command() -> list[str]:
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


def _print_command(
    command: list[str], *, temporary_root: Path, stdout: str, stderr: str
) -> None:
    root = str(temporary_root)
    rendered = [argument.replace(root, "[TEMP]") for argument in command]
    print(f"$ {shlex.join(rendered)}")
    if stdout:
        print(stdout.replace(root, "[TEMP]").rstrip())
    if stderr:
        print(stderr.replace(root, "[TEMP]").rstrip(), file=sys.stderr)


def _run_atlas(
    *arguments: str, temporary_root: Path
) -> subprocess.CompletedProcess[str]:
    command = [*_cli_command(), *arguments]
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        env=_environment(),
        check=False,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode:
        rendered = shlex.join(command)
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{rendered}\n"
            f"stdout:\n{result.stdout}\n"
            f"stderr:\n{result.stderr}"
        )
    _print_command(
        command,
        temporary_root=temporary_root,
        stdout=result.stdout,
        stderr=result.stderr,
    )
    return result


def _search(
    project_index: Path, query: str, *, temporary_root: Path
) -> list[dict[str, Any]]:
    result = _run_atlas(
        "search",
        query,
        "--atlas",
        str(project_index),
        "--kind",
        "function",
        "--format",
        "json",
        temporary_root=temporary_root,
    )
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise AssertionError(f"搜索没有输出有效 JSON：{result.stdout!r}") from error
    if report.get("schema") != "codebase-atlas.symbol-search.v1":
        raise AssertionError(f"搜索 JSON schema 不兼容：{report!r}")
    data = report.get("data")
    if not isinstance(data, dict):
        raise TypeError(f"搜索 JSON 的 data 必须是对象：{report!r}")
    results = data.get("results")
    if not isinstance(results, list):
        raise TypeError(f"搜索 JSON 的 results 必须是列表：{report!r}")
    return results


def _assert_symbol(
    results: list[dict[str, Any]], expected_name: str, *, present: bool
) -> None:
    found = any(result.get("name") == expected_name for result in results)
    if found != present:
        expectation = "应出现" if present else "不应再出现"
        raise AssertionError(
            f"搜索结果{expectation}符号 {expected_name!r}：{results!r}"
        )


def main() -> int:
    old_symbol = "recurrence_original_marker"
    new_symbol = "recurrence_refreshed_marker"
    with tempfile.TemporaryDirectory(prefix="atlas-ruff-recurrence-") as temporary:
        temporary_root = Path(temporary)
        project = temporary_root / "project"
        project.mkdir()
        source = project / "example.py"
        source.write_text(
            f"def {old_symbol}(value):\n    return value + 1\n",
            encoding="utf-8",
        )
        atlas = project / ".atlas"

        print("建立临时仓索引：")
        _run_atlas(
            "scan",
            str(project),
            "--out",
            str(atlas),
            temporary_root=temporary_root,
        )
        if not (atlas / "index.json").is_file():
            raise AssertionError("scan 没有生成临时项目的 .atlas/index.json")
        print("首次符号查询（旧符号应存在）：")
        _assert_symbol(
            _search(atlas, old_symbol, temporary_root=temporary_root),
            old_symbol,
            present=True,
        )

        source.write_text(
            f"def {new_symbol}(value):\n    return value + 2\n",
            encoding="utf-8",
        )
        print("修改源码并增量刷新：")
        _run_atlas(
            "incremental-index",
            str(project),
            "--atlas",
            str(atlas),
            temporary_root=temporary_root,
        )

        print("刷新后查询（新符号应存在）：")
        _assert_symbol(
            _search(atlas, new_symbol, temporary_root=temporary_root),
            new_symbol,
            present=True,
        )
        print("刷新后查询（旧符号应不存在）：")
        _assert_symbol(
            _search(atlas, old_symbol, temporary_root=temporary_root),
            old_symbol,
            present=False,
        )

    print("冒烟通过：索引已建立，增量刷新后新符号可检索，旧符号已消失。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
