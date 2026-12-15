"""通过真实 CLI 冒烟检查符号查询 JSON 导出。"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _run_cli(*arguments: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "atlas", *arguments]
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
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
    (project / "catalog.py").write_text(
        "def find_product(product_id):\n    return f'product:{product_id}'\n",
        encoding="utf-8",
    )


def _assert_export(export: Path) -> None:
    try:
        report = json.loads(export.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise AssertionError(f"search JSON 导出无效：{export}") from error

    if report.get("schema") != "codebase-atlas.symbol-search.v1":
        raise AssertionError(f"JSON 导出的 schema 标识不正确：{report!r}")

    data = report.get("data")
    if not isinstance(data, dict):
        raise TypeError(f"JSON 导出的 data 必须是对象：{report!r}")
    if data.get("query") != "find_product":
        raise AssertionError(f"JSON 导出的查询词不正确：{report!r}")

    results = data.get("results", [])
    match = next(
        (result for result in results if result.get("qualname") == "find_product"),
        None,
    )
    if match is None:
        raise AssertionError(f"JSON 导出没有 find_product 结果：{report!r}")
    if match.get("path") != "catalog.py" or match.get("line") != 1:
        raise AssertionError(f"JSON 导出的符号位置不正确：{match!r}")
    if "def find_product(product_id):" not in match.get("source", ""):
        raise AssertionError(f"JSON 导出没有包含符号源码：{match!r}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-query-json-") as temporary:
        project = Path(temporary) / "project"
        project.mkdir()
        _write_fixture(project)
        atlas = project / ".atlas"
        export = Path(temporary) / "search.json"

        _run_cli("scan", str(project), "--out", str(atlas))
        if not (atlas / "index.json").is_file():
            raise AssertionError("scan 没有生成 .atlas/index.json")

        _run_cli(
            "search",
            "find_product",
            "--atlas",
            str(atlas),
            "--kind",
            "function",
            "--format",
            "json",
            "--output",
            str(export),
        )
        if not export.is_file():
            raise AssertionError("search 没有写入 JSON 导出文件")
        _assert_export(export)

    print("查询 JSON 冒烟通过：真实 CLI 导出查询词、源码位置和源码片段。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
