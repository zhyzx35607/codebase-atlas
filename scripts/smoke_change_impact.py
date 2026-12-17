"""Smoke-check indexed file/symbol change-impact queries and Markdown export."""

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
        encoding="utf-8",
        timeout=60,
    )
    if result.returncode:
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _git(project: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(project), *arguments],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout.strip()


def _assert_contains(output: str, *expected: str) -> None:
    missing = [item for item in expected if item not in output]
    if missing:
        raise AssertionError(f"影响报告缺少 {missing!r}：\n{output}")


def _write_fixture(project: Path) -> None:
    package = project / "sample_store"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "pricing.py").write_text(
        "def calculate_discount(amount):\n    return amount * 0.1\n",
        encoding="utf-8",
    )
    (package / "checkout.py").write_text(
        "from sample_store.pricing import calculate_discount\n"
        "\n"
        "def build_invoice(amount):\n"
        "    return amount - calculate_discount(amount)\n",
        encoding="utf-8",
    )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-change-impact-query-") as temporary:
        root = Path(temporary)
        project = root / "project"
        project.mkdir()
        _git(project, "init", "--quiet", "--template=")
        _git(project, "config", "user.name", "Atlas Smoke")
        _git(project, "config", "user.email", "atlas-smoke@example.invalid")
        _write_fixture(project)
        _git(project, "add", "--all")
        _git(project, "commit", "--quiet", "-m", "建立折扣与结账调用关系")

        index = root / "atlas-index"
        _run_cli("scan", str(project), "--out", str(index))
        index_file = index / "index.json"
        if not index_file.is_file():
            raise AssertionError(f"scan 没有生成索引：{index_file}")

        file_query = _run_cli(
            "change-impact-query",
            "--repo",
            str(project),
            "--file",
            "sample_store/pricing.py",
            "--atlas",
            str(index),
        )
        _assert_contains(
            file_query.stdout,
            "sample_store/pricing.py",
            "calculate_discount",
            "build_invoice",
        )

        markdown_path = root / "reports" / "discount-impact.md"
        symbol_query = _run_cli(
            "change-impact-query",
            "--repo",
            str(project),
            "--symbol",
            "sample_store.pricing.calculate_discount",
            "--atlas",
            str(index),
            "--markdown",
            str(markdown_path),
        )
        _assert_contains(
            symbol_query.stdout,
            "sample_store.pricing.calculate_discount",
            "build_invoice",
        )
        if not markdown_path.is_file():
            raise AssertionError("change-impact-query 没有写出 Markdown 报告")
        _assert_contains(
            markdown_path.read_text(encoding="utf-8"),
            "sample_store.pricing.calculate_discount",
            "build_invoice",
            "sample_store/checkout.py",
        )

    print("变更影响查询冒烟通过：已核对文件查询、符号调用者和 Markdown 导出。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
