"""通过已注册的 Atlas CLI 检查索引符号和调用者查询。"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _cli_command() -> list[str]:
    """Resolve an installed CLI, with the source-tree module as fallback."""
    for name in ("codebase-atlas", "atlas"):
        executable = shutil.which(name)
        if executable:
            return [executable]
    return [sys.executable, "-m", "atlas"]


def _environment() -> dict[str, str]:
    environment = os.environ.copy()
    source = str(REPOSITORY / "src")
    current = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = os.pathsep.join(
        item for item in (source, current) if item
    )
    return environment


def _run_cli(*arguments: str) -> subprocess.CompletedProcess[str]:
    command = _cli_command() + list(arguments)
    rendered = shlex.join(command)
    print(f"$ {rendered}", flush=True)
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        env=_environment(),
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    print(f"stdout:\n{result.stdout}", flush=True)
    print(f"stderr:\n{result.stderr}", flush=True)
    print(f"exit code: {result.returncode}", flush=True)
    if result.returncode:
        raise RuntimeError(f"命令失败（{result.returncode}）：{rendered}")
    return result


def _write_fixture(project: Path) -> None:
    (project / "catalog.py").write_text(
        "def find_product(product_id):\n    return product_id\n",
        encoding="utf-8",
    )
    (project / "checkout.py").write_text(
        "from catalog import find_product as lookup\n"
        "\n"
        "def checkout(product_id):\n"
        "    return lookup(product_id)\n",
        encoding="utf-8",
    )


def _assert_contains(output: str, *expected: str) -> None:
    missing = [item for item in expected if item not in output]
    if missing:
        raise AssertionError(f"CLI 查询输出缺少 {missing!r}：\n{output}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-ci-index-query-") as temporary:
        project = Path(temporary) / "project"
        project.mkdir()
        _write_fixture(project)
        atlas = project / ".atlas"

        _run_cli("scan", str(project), "--out", str(atlas))
        index_path = atlas / "index.json"
        if not index_path.is_file():
            raise AssertionError("scan 没有生成 .atlas/index.json")

        symbol_query = _run_cli(
            "search",
            "find_product",
            "--atlas",
            str(atlas),
            "--kind",
            "function",
        )
        _assert_contains(
            symbol_query.stdout,
            "函数  find_product  catalog.py:1",
            "1 | def find_product(product_id):",
            "2 |     return product_id",
        )

        query = _run_cli(
            "callers",
            str(project),
            "--atlas",
            str(atlas),
            "--symbol",
            "catalog.find_product",
            "--depth",
            "1",
        )
        _assert_contains(
            query.stdout,
            "函数调用者：catalog.find_product",
            "目标位置：catalog.py:1",
            "第 1 层：checkout.checkout（checkout.py:3）",
            "调用位置：checkout.py:4",
            "调用语句：lookup(product_id)",
        )

    print("CI 索引查询冒烟通过：真实 CLI 已核对符号搜索、调用位置和源码片段。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
