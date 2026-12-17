"""在临时 Git 仓库中实跑 Git 改动影响 CLI。"""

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
    source = project / "src"
    source.mkdir()
    (source / "pricing.py").write_text(
        "def calculate_discount(amount):\n    return amount * 0.1\n",
        encoding="utf-8",
    )
    (source / "checkout.py").write_text(
        "from pricing import calculate_discount\n"
        "\n"
        "def build_invoice(amount):\n"
        "    discount = calculate_discount(amount)\n"
        "    return amount - discount\n",
        encoding="utf-8",
    )
    (project / "README.md").write_text("# 示例仓库\n", encoding="utf-8")


def _run_working_tree(project: Path, report: Path) -> str:
    result = _run_cli(
        "change-impact",
        "--repo",
        str(project),
        "--working-tree",
        "--html",
        str(report),
    )
    if not report.is_file():
        raise AssertionError(f"change-impact 没有生成 HTML 报告：{report}")
    return result.stdout


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-change-impact-") as temporary:
        root = Path(temporary)
        project = root / "shop"
        project.mkdir()
        _git(project, "init", "--quiet", "--template=")
        _git(project, "config", "user.name", "Atlas Smoke")
        _git(project, "config", "user.email", "atlas-smoke@example.invalid")
        _write_fixture(project)
        _git(project, "add", "--all")
        _git(project, "commit", "--quiet", "-m", "建立折扣计算与结账调用关系")

        index = root / "atlas-index"
        _run_cli("scan", str(project), "--out", str(index))
        file_query = _run_cli(
            "change-impact-query",
            "--repo",
            str(project),
            "--file",
            "src/pricing.py",
            "--atlas",
            str(index),
        )
        _assert_contains(
            file_query.stdout, "src/pricing.py", "calculate_discount", "build_invoice"
        )

        markdown_path = root / "reports" / "discount-impact.md"
        symbol_query = _run_cli(
            "change-impact-query",
            "--repo",
            str(project),
            "--symbol",
            "calculate_discount",
            "--atlas",
            str(index),
            "--markdown",
            str(markdown_path),
        )
        _assert_contains(symbol_query.stdout, "calculate_discount", "build_invoice")
        if not markdown_path.is_file():
            raise AssertionError("change-impact-query 没有写出 Markdown 报告")
        _assert_contains(
            markdown_path.read_text(encoding="utf-8"),
            "calculate_discount",
            "build_invoice",
            "src/checkout.py",
            "src/pricing.py",
        )

        pricing = project / "src" / "pricing.py"
        pricing.write_text(
            pricing.read_text(encoding="utf-8").replace("0.1", "0.2"),
            encoding="utf-8",
        )
        impact_report = root / "reports" / "working-tree-impact.html"
        impact = _run_working_tree(project, impact_report)
        _assert_contains(
            impact,
            "M src/pricing.py",
            "calculate_discount（src/pricing.py:1）",
            "调用者：checkout.build_invoice（src/checkout.py:4）",
        )
        _assert_contains(
            impact_report.read_text(encoding="utf-8"),
            "calculate_discount",
            "src/pricing.py:1",
            "build_invoice",
            "src/checkout.py:4",
        )

        _git(project, "restore", "--worktree", "--staged", "--", "src/pricing.py")
        clean_report = root / "reports" / "clean-working-tree.html"
        clean = _run_working_tree(project, clean_report)
        _assert_contains(clean, "没有发现差异文件。")

        (project / "README.md").write_text(
            "# 示例仓库\n\n补充纯文档说明。\n", encoding="utf-8"
        )
        unindexed_report = root / "reports" / "unindexed-change.html"
        unindexed = _run_working_tree(project, unindexed_report)
        _assert_contains(
            unindexed,
            "README.md",
            "未在差异行中发现可定位的函数或模块符号。",
        )

    print("Git 改动影响冒烟通过：已核对变更符号、定义、调用位置及两类中文提示。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
