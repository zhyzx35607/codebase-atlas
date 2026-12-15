"""通过真实 Atlas CLI 冒烟检查符号调用者查询。"""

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
    """Use an official CLI entry point, falling back to the source tree."""

    for executable in ("codebase-atlas", "atlas"):
        path = shutil.which(executable)
        if path:
            return [path]
    uv = shutil.which("uv")
    if uv:
        return [uv, "run", "atlas"]
    return [sys.executable, "-m", "codebase_atlas"]


def _environment() -> dict[str, str]:
    environment = os.environ.copy()
    temporary_root = Path(environment.get("TMPDIR", tempfile.gettempdir()))
    temporary_root.mkdir(parents=True, exist_ok=True)
    source = str(REPOSITORY / "src")
    current = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = os.pathsep.join(
        item for item in (source, current) if item
    )
    environment["UV_CACHE_DIR"] = str(temporary_root / "uv-cache")
    environment["UV_PROJECT_ENVIRONMENT"] = str(temporary_root / "venv")
    return environment


def _run(
    command: list[str], *, cwd: Path = REPOSITORY
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=cwd,
        env=_environment(),
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode:
        rendered = " ".join(command)
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{rendered}\n"
            f"stdout:\n{result.stdout}\n"
            f"stderr:\n{result.stderr}"
        )
    return result


def _write_fixture(project: Path) -> None:
    (project / "app.py").write_text(
        "def leaf(value):\n"
        "    return value * 2\n"
        "\n"
        "def direct(value):\n"
        "    return leaf(value)\n"
        "\n"
        "def top(value):\n"
        "    return direct(value)\n"
        "\n"
        "def unused(value):\n"
        "    return value\n",
        encoding="utf-8",
    )


def _read_index(atlas: Path) -> dict[str, object]:
    index_path = atlas / "index.json"
    if not index_path.is_file():
        raise AssertionError("scan 没有生成 .atlas/index.json")
    return json.loads(index_path.read_text(encoding="utf-8"))


def _assert_index_contains_leaf(atlas: Path) -> None:
    index = _read_index(atlas)
    symbols = index.get("symbols", [])
    leaf = next(
        (
            symbol
            for symbol in symbols
            if symbol.get("module") == "app" and symbol.get("qualname") == "leaf"
        ),
        None,
    )
    if leaf is None:
        raise AssertionError(f"index.json 没有找到 app.leaf：{index!r}")
    if leaf.get("path") != "app.py":
        raise AssertionError(f"app.leaf 的文件路径不正确：{leaf!r}")
    line = leaf.get("lineno", leaf.get("line"))
    if line != 1:
        raise AssertionError(f"app.leaf 的源码行应为 1，实际为 {line!r}")


def _assert_output_contains(output: str, *expected: str) -> None:
    missing = [item for item in expected if item not in output]
    if missing:
        raise AssertionError(f"调用者输出缺少 {missing!r}：\n{output}")


def main() -> int:
    command = _cli_command()
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-symbol-callers-", dir=temporary_root
    ) as temporary:
        project = Path(temporary) / "project"
        project.mkdir()
        _write_fixture(project)

        atlas = project / ".atlas"
        _run(command + ["scan", str(project), "--out", str(atlas)])
        _assert_index_contains_leaf(atlas)

        leaf_callers = _run(
            command
            + [
                "callers",
                str(project),
                "--symbol",
                "app.leaf",
                "--depth",
                "2",
                "--atlas",
                str(atlas),
            ]
        )
        _assert_output_contains(
            leaf_callers.stdout,
            "函数调用者：app.leaf",
            "目标位置：app.py:1",
            "第 1 层：app.direct（app.py:4）",
            "调用位置：app.py:5",
            "调用语句：leaf(value)",
            "第 2 层：app.top（app.py:7）",
            "调用位置：app.py:8",
            "调用语句：direct(value)",
        )

        unused_callers = _run(
            command
            + [
                "callers",
                str(project),
                "--symbol",
                "app.unused",
                "--depth",
                "2",
                "--atlas",
                str(atlas / "index.json"),
            ]
        )
        _assert_output_contains(
            unused_callers.stdout,
            "函数调用者：app.unused",
            "目标位置：app.py:10",
            "未发现可静态解析的调用者。",
        )

    print("符号调用者冒烟通过：真实 CLI 已核对索引、两层调用链和无调用提示。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
