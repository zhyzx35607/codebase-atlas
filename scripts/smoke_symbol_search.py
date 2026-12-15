"""通过真实 CLI 冒烟检查函数、类及无匹配符号搜索。"""

from __future__ import annotations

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
        "class Catalog:\n"
        "    def __init__(self, items):\n"
        "        self.items = items\n"
        "\n"
        "def build_catalog(items):\n"
        "    return Catalog(items)\n",
        encoding="utf-8",
    )


def _assert_search_result(
    result: subprocess.CompletedProcess[str],
    kind: str,
    name: str,
    location: str,
    source: str,
) -> None:
    rows = [
        line.split()
        for line in result.stdout.splitlines()
        if line.split() and line.split()[0] in {"类", "函数", "方法", "文件"}
    ]
    if rows != [[kind, name, location]]:
        raise AssertionError(
            f"CLI 搜索应仅返回 {kind} {name} {location}：\n{result.stdout}"
        )
    if source not in result.stdout:
        raise AssertionError(f"CLI 搜索未显示源码片段 {source!r}：\n{result.stdout}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-symbol-search-") as temporary:
        project = Path(temporary) / "project"
        project.mkdir()
        _write_fixture(project)
        atlas = project / ".atlas"

        _run_cli("scan", str(project), "--out", str(atlas))
        if not (atlas / "index.json").is_file():
            raise AssertionError("scan 没有生成 .atlas/index.json")

        function_search = _run_cli(
            "search",
            "bldctlg",
            "--atlas",
            str(atlas),
            "--kind",
            "function",
        )
        _assert_search_result(
            function_search,
            "函数",
            "build_catalog",
            "catalog.py:5",
            "def build_catalog(items):",
        )

        class_search = _run_cli(
            "search",
            "ctlg",
            "--atlas",
            str(atlas),
            "--kind",
            "class",
        )
        _assert_search_result(
            class_search, "类", "Catalog", "catalog.py:1", "class Catalog:"
        )

        missing_search = _run_cli(
            "search",
            "does_not_exist",
            "--atlas",
            str(atlas),
        )
        expected_hint = "没有找到与“does_not_exist”匹配的符号或文件。"
        if missing_search.stdout.strip() != expected_hint:
            raise AssertionError(f"CLI 没有给出无匹配提示：\n{missing_search.stdout}")

    print("符号搜索冒烟通过：真实 CLI 已核对函数/类的源码位置、片段及无匹配提示。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
