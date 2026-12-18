"""在临时 Git 仓库中实跑暂存与未暂存影响分析 CLI。"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _git(project: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(project), *arguments],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout.strip()


def _repository_state(project: Path) -> dict[str, str]:
    staged = _git(project, "diff", "--cached", "--binary", "HEAD", "--")
    return {
        "head": _git(project, "rev-parse", "HEAD"),
        "status": _git(project, "status", "--porcelain=v1", "--untracked-files=all"),
        "index": _git(project, "ls-files", "-s"),
        "staged_sha256": hashlib.sha256(staged.encode("utf-8")).hexdigest(),
    }


def _run_cli(project: Path, *arguments: str) -> str:
    before = _repository_state(project)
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
    after = _repository_state(project)
    if after != before:
        raise AssertionError(
            f"{' '.join(command)} 修改了测试仓库 Git 状态：{before!r} -> {after!r}"
        )
    if result.returncode:
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result.stdout


def _assert_contains(output: str, *expected: str) -> None:
    missing = [item for item in expected if item not in output]
    if missing:
        raise AssertionError(f"影响报告缺少 {missing!r}：\n{output}")


def _assert_excludes(output: str, *unexpected: str) -> None:
    present = [item for item in unexpected if item in output]
    if present:
        raise AssertionError(f"影响报告不应包含 {present!r}：\n{output}")


def _write_fixture(project: Path) -> None:
    source = project / "src"
    source.mkdir()
    (source / "pricing.py").write_text(
        "def calculate_discount(amount):\n"
        "    return amount * 0.1\n"
        "\n"
        "def calculate_tax(amount):\n"
        "    return amount * 0.05\n"
        "\n"
        "def calculate_shipping(amount):\n"
        "    return 5\n",
        encoding="utf-8",
    )
    (source / "retired.py").write_text(
        "def deprecated_rule():\n"
        "    return 'legacy'\n",
        encoding="utf-8",
    )
    (source / "checkout.py").write_text(
        "from pricing import calculate_discount, calculate_tax, calculate_shipping\n"
        "\n"
        "def build_invoice(amount):\n"
        "    return amount - calculate_discount(amount)\n"
        "\n"
        "def estimate_tax(amount):\n"
        "    return calculate_tax(amount)\n"
        "\n"
        "def quote_shipping(amount):\n"
        "    return calculate_shipping(amount)\n",
        encoding="utf-8",
    )
    (source / "flags.py").write_text(
        "def is_enabled(value):\n"
        "    return bool(value)\n"
        "\n"
        "def fallback_enabled():\n"
        "    return False\n"
        "\n"
        "def read_config():\n"
        "    enabled = True\n"
        "    retries = 3\n"
        "    return enabled, retries\n",
        encoding="utf-8",
    )
    (source / "constants.py").write_text(
        "FEATURE_ENABLED = True\n",
        encoding="utf-8",
    )
    docs = project / "docs"
    docs.mkdir()
    (docs / "notes.txt").write_text("Baseline documentation.\n", encoding="utf-8")


def _working_tree_impact(
    project: Path,
    index: Path,
    scope: str,
    output: Path | None = None,
) -> str:
    arguments = [
        "working-tree-impact",
        "--repo",
        str(project),
        "--scope",
        scope,
        "--atlas",
        str(index),
    ]
    if output is not None:
        output_path = output.resolve()
        if (
            output_path == project.resolve()
            or project.resolve() in output_path.parents
        ):
            raise AssertionError(f"Markdown 报告必须写在仓库外：{output}")
        arguments.extend(("--output", str(output)))
    return _run_cli(project, *arguments)


def _assert_no_change(output: str, scope: str) -> None:
    if output.strip() != "没有发现差异文件。":
        raise AssertionError(f"{scope} 无改动输出不正确：\n{output}")


def _assert_discount_report(report: str) -> None:
    _assert_contains(
        report,
        "calculate_discount",
        "src/pricing.py:1",
        "def calculate_discount(amount):",
        "return amount * 0.2",
        "build_invoice",
        "src/checkout.py:4",
        "calculate_discount(amount)",
        "return amount - calculate_discount(amount)",
    )
    _assert_excludes(
        report,
        "calculate_tax",
        "estimate_tax",
        "src/checkout.py:7",
        "calculate_shipping",
        "quote_shipping",
        "src/checkout.py:10",
    )


def _assert_tax_report(report: str) -> None:
    _assert_contains(
        report,
        "calculate_tax",
        "src/pricing.py:4",
        "def calculate_tax(amount):",
        "return amount * 0.07",
        "estimate_tax",
        "src/checkout.py:7",
        "calculate_tax(amount)",
        "return calculate_tax(amount)",
    )


def _assert_deleted_and_unsupported_report(report: str) -> None:
    _assert_contains(
        report,
        "deprecated_rule",
        "src/retired.py:1",
        "已删除",
        "def deprecated_rule():",
        "return 'legacy'",
        "docs/notes.txt",
        "未映射：仅支持 Python 文件的符号和调用关系分析。",
    )


def _assert_insertion_report(report: str) -> None:
    _assert_contains(
        report,
        "is_enabled",
        "return False",
        "直接调用方",
    )
    _assert_excludes(report, "fallback_enabled", "read_config")


def _assert_unmapped_constant_report(report: str) -> None:
    _assert_contains(
        report,
        "src/constants.py",
        "差异行无法映射到现有索引中的符号范围。",
    )
    _assert_excludes(report, "FEATURE_ENABLED")


def _read_markdown_report(path: Path) -> str:
    if not path.is_file():
        raise AssertionError(f"Markdown 报告未生成：{path}")
    report = path.read_text(encoding="utf-8")
    first_line = next((line for line in report.splitlines() if line.strip()), "")
    if not first_line.startswith("# "):
        raise AssertionError(f"导出内容未呈现 Markdown 标题：\n{report}")
    return report


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir())).expanduser()
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-working-tree-impact-", dir=temporary_root
    ) as temporary:
        root = Path(temporary)
        project = root / "shop"
        project.mkdir()
        _git(project, "init", "--quiet", "--template=")
        _git(project, "config", "user.name", "Atlas Smoke")
        _git(project, "config", "user.email", "atlas-smoke@example.invalid")
        _write_fixture(project)
        _git(project, "add", "--all")
        _git(project, "commit", "--quiet", "-m", "建立费率函数与调用关系")

        index = root / "atlas-index"
        _run_cli(project, "scan", str(project), "--out", str(index))
        if not (index / "index.json").is_file():
            raise AssertionError(f"真实 Atlas 索引不存在：{index / 'index.json'}")

        for scope in ("staged", "unstaged"):
            clean_report = _working_tree_impact(project, index, scope)
            _assert_no_change(clean_report, scope)

        pricing = project / "src" / "pricing.py"
        original = pricing.read_text(encoding="utf-8")
        staged_version = original.replace("amount * 0.1", "amount * 0.2", 1)
        pricing.write_text(staged_version, encoding="utf-8")
        _git(project, "add", "--", "src/pricing.py")

        unstaged_version = staged_version.replace("amount * 0.05", "amount * 0.07", 1)
        pricing.write_text(unstaged_version, encoding="utf-8")

        reports = root / "reports"
        staged_markdown = reports / "staged-impact.md"
        staged_report = _working_tree_impact(project, index, "staged")
        _assert_discount_report(staged_report)
        _working_tree_impact(project, index, "staged", staged_markdown)
        _assert_discount_report(_read_markdown_report(staged_markdown))

        unstaged_markdown = reports / "unstaged-impact.md"
        unstaged_report = _working_tree_impact(project, index, "unstaged")
        _assert_tax_report(unstaged_report)
        _working_tree_impact(project, index, "unstaged", unstaged_markdown)
        _assert_tax_report(_read_markdown_report(unstaged_markdown))

        checkout = project / "src" / "checkout.py"
        checkout_original = checkout.read_text(encoding="utf-8")
        checkout.write_text(
            "# staged offset 1\n# staged offset 2\n# staged offset 3\n"
            + checkout_original,
            encoding="utf-8",
        )
        _git(project, "add", "--", "src/checkout.py")
        staged_offset_report = _working_tree_impact(project, index, "staged")
        _assert_contains(
            staged_offset_report,
            "build_invoice",
            "src/checkout.py:4",
            "源码：return amount - calculate_discount(amount)",
        )
        _assert_excludes(staged_offset_report, "源码：# staged offset 3")

        checkout.write_text(
            "# unstaged offset 1\n# unstaged offset 2\n# unstaged offset 3\n"
            + checkout.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        staged_snapshot = root / "staged-baseline"
        staged_snapshot.mkdir()
        _git(project, "checkout-index", "--all", f"--prefix={staged_snapshot}/")
        unstaged_index = root / "atlas-staged-index"
        _run_cli(project, "scan", str(staged_snapshot), "--out", str(unstaged_index))
        unstaged_offset_report = _working_tree_impact(
            project, unstaged_index, "unstaged"
        )
        _assert_contains(
            unstaged_offset_report,
            "estimate_tax",
            "src/checkout.py:10",
            "源码：return calculate_tax(amount)",
        )
        _assert_excludes(
            unstaged_offset_report,
            "源码：return amount - calculate_discount(amount)",
        )

        flags = project / "src" / "flags.py"
        flags_original = flags.read_text(encoding="utf-8")
        flags.write_text(
            flags_original.replace(
                "def is_enabled(value):\n",
                "def is_enabled(value):\n"
                "    if value is None:\n"
                "        return False\n",
                1,
            ),
            encoding="utf-8",
        )
        insertion_report = _working_tree_impact(project, index, "unstaged")
        _assert_insertion_report(insertion_report)

        flags.write_text(
            flags_original.replace("    retries = 3\n", "", 1),
            encoding="utf-8",
        )
        _git(project, "add", "--", "src/flags.py")
        deletion_report = _working_tree_impact(project, index, "staged")
        _assert_contains(deletion_report, "read_config")
        _assert_excludes(deletion_report, "fallback_enabled")

        constants = project / "src" / "constants.py"
        constants.write_text(
            "CACHE_ENABLED = False\nFEATURE_ENABLED = False\n",
            encoding="utf-8",
        )
        unmapped_report = _working_tree_impact(project, index, "unstaged")
        _assert_unmapped_constant_report(unmapped_report)

        _git(project, "rm", "--", "src/retired.py")
        notes = project / "docs" / "notes.txt"
        notes.write_text("Updated documentation.\n", encoding="utf-8")
        _git(project, "add", "--", "docs/notes.txt")
        deletion_report = _working_tree_impact(project, index, "staged")
        _assert_deleted_and_unsupported_report(deletion_report)

    print(
        "暂存与未暂存改动影响冒烟通过：已核对定义与源码片段、直接调用路径/行号/"
        "片段、已删除符号、非 Python 文件未映射、范围隔离、外部 Markdown 导出、"
        "无差异提示及 Git 状态/index 保持。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
