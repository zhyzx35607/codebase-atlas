"""通过真实 Atlas CLI 检查符号 Markdown 上下文包。"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _environment() -> dict[str, str]:
    environment = os.environ.copy()
    source = str(REPOSITORY / "src")
    current = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = os.pathsep.join(
        item for item in (source, current) if item
    )
    return environment


def _run_cli(
    *arguments: str, expected_returncode: int = 0
) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "codebase_atlas", *arguments]
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        env=_environment(),
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    if result.returncode != expected_returncode:
        raise RuntimeError(
            f"命令返回状态码 {result.returncode}，预期为 {expected_returncode}："
            f"{' '.join(command)}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _write_fixture(project: Path) -> dict[str, str]:
    files = {
        "app/__init__.py": "",
        "app/logic.py": ("def compute(value):\n    return value + 1\n"),
        "app/alternate.py": ("def compute(value):\n    return value * 2\n"),
        "app/caller.py": (
            "from .logic import compute\n\ndef run(value):\n    return compute(value)\n"
        ),
        "app/unresolved.py": ("def maybe_compute(value):\n    return compute(value)\n"),
        "app/models.py": (
            "class Cart:\n    def total(self, amount):\n        return amount\n"
            "\n"
            "class Invoice:\n    def total(self, amount):\n        return amount * 2\n"
        ),
        "node_modules/ignored.py": (
            "def compute(value):\n    return 'EXCLUDED_SENTINEL'\n"
        ),
    }
    for relative_path, source in files.items():
        path = project / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    return files


def _assert_contains(markdown: str, *expected: str) -> None:
    missing = [text for text in expected if text not in markdown]
    if missing:
        raise AssertionError(f"上下文包缺少 {missing!r}：\n{markdown}")


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-symbol-context-", dir=temporary_root
    ) as temporary:
        temporary_path = Path(temporary)
        project = temporary_path / "project"
        project.mkdir()
        fixture = _write_fixture(project)
        source_snapshot = {
            relative_path: (project / relative_path).read_bytes()
            for relative_path in fixture
        }
        atlas = temporary_path / "atlas"
        scan = _run_cli("scan", str(project), "--out", str(atlas))
        if "已索引" not in scan.stdout:
            raise AssertionError(f"scan 未报告索引完成：\n{scan.stdout}")

        report = temporary_path / "compute.md"
        ambiguous = _run_cli(
            "symbol-context",
            "compute",
            "--atlas",
            str(atlas),
            "--output",
            str(report),
        )
        if "已保存符号上下文包" not in ambiguous.stdout:
            raise AssertionError(f"CLI 未报告上下文包已保存：\n{ambiguous.stdout}")
        ambiguous_markdown = report.read_text(encoding="utf-8")
        _assert_contains(
            ambiguous_markdown,
            "发现多个同名定义",
            "app/logic.py:1",
            "app/alternate.py:1",
            "--path",
        )

        _run_cli(
            "symbol-context",
            "compute",
            "--atlas",
            str(atlas),
            "--path",
            "app/logic.py",
            "--line",
            "1",
            "--output",
            str(report),
        )
        selected_markdown = report.read_text(encoding="utf-8")
        _assert_contains(
            selected_markdown,
            "app/logic.py:1",
            "def compute(value):",
            "return value + 1",
            "app/caller.py:1",
            "1 | from .logic import compute",
            "app/caller.py:4",
            "4 |     return compute(value)",
            "app/unresolved.py:2",
            "未解析",
            "索引中可识别",
        )
        if "app/alternate.py:1" in selected_markdown:
            raise AssertionError(f"路径选择仍包含另一个同名定义：\n{selected_markdown}")
        if (
            "EXCLUDED_SENTINEL" in selected_markdown
            or "node_modules/" in selected_markdown
        ):
            raise AssertionError(f"上下文包包含索引排除目录：\n{selected_markdown}")

        missing_path = _run_cli(
            "symbol-context",
            "compute",
            "--atlas",
            str(atlas),
            "--line",
            "1",
            expected_returncode=2,
        )
        _assert_contains(missing_path.stderr, "使用 --line 时必须同时指定 --path")
        for line in ("0", "-1", "invalid"):
            invalid_line = _run_cli(
                "symbol-context",
                "compute",
                "--atlas",
                str(atlas),
                "--path",
                "app/logic.py",
                "--line",
                line,
                expected_returncode=2,
            )
            _assert_contains(invalid_line.stderr, "必须为正整数")

        malformed_index = temporary_path / "malformed.json"
        malformed_index.write_text("{", encoding="utf-8")
        for invalid_atlas in (temporary_path / "missing-atlas", malformed_index):
            invalid_index = _run_cli(
                "symbol-context",
                "compute",
                "--atlas",
                str(invalid_atlas),
                expected_returncode=2,
            )
            _assert_contains(invalid_index.stderr, "索引")
            if "Traceback" in invalid_index.stderr:
                raise AssertionError(f"非法索引导致异常堆栈：\n{invalid_index.stderr}")

        source_link = temporary_path / "source-link.md"
        source_link.symlink_to(project / "app/alternate.py")
        source_hardlink = temporary_path / "source-hardlink.md"
        os.link(project / "app/caller.py", source_hardlink)
        for unsafe_output in (
            project / "app/logic.py",
            source_link,
            source_hardlink,
            atlas / "index.json",
        ):
            rejected_output = _run_cli(
                "symbol-context",
                "compute",
                "--atlas",
                str(atlas / "index.json"),
                "--path",
                "app/logic.py",
                "--output",
                str(unsafe_output),
                expected_returncode=2,
            )
            _assert_contains(rejected_output.stderr, "不能覆盖已索引源码或索引文件")

        caller = project / "app/caller.py"
        modified_source = (
            "from .alternate import compute as NEW_UNINDEXED_IMPORT\n"
            + fixture["app/caller.py"].split("\n", 1)[1]
        ).encode("utf-8")
        try:
            caller.write_bytes(modified_source)
            stale_pack = _run_cli(
                "symbol-context",
                "compute",
                "--atlas",
                str(atlas),
                "--path",
                "app/logic.py",
            )
            if "NEW_UNINDEXED_IMPORT" in stale_pack.stdout:
                raise AssertionError(
                    f"上下文包混入未索引的新源码：\n{stale_pack.stdout}"
                )
            if caller.read_bytes() != modified_source:
                raise AssertionError("CLI 修改了索引后发生变化的源码。")
        finally:
            caller.write_bytes(source_snapshot["app/caller.py"])

        class_pack = _run_cli(
            "symbol-context",
            "Cart",
            "--atlas",
            str(atlas),
        )
        _assert_contains(class_pack.stdout, "app/models.py:1", "class Cart:")

        methods = _run_cli(
            "symbol-context",
            "total",
            "--atlas",
            str(atlas),
            "--path",
            "app/models.py",
        )
        _assert_contains(
            methods.stdout,
            "发现多个同名定义",
            "app/models.py:2",
            "app/models.py:6",
        )
        selected_method = _run_cli(
            "symbol-context",
            "total",
            "--atlas",
            str(atlas),
            "--path",
            "app/models.py",
            "--line",
            "6",
        )
        _assert_contains(
            selected_method.stdout,
            "Invoice.total",
            "app/models.py:6",
            "return amount * 2",
        )
        if "Cart.total" in selected_method.stdout:
            raise AssertionError(
                f"行号未消除同文件方法歧义：\n{selected_method.stdout}"
            )

        missing = _run_cli(
            "symbol-context",
            "missing_symbol",
            "--atlas",
            str(atlas),
        )
        _assert_contains(missing.stdout, "未找到符号定义", "missing_symbol")

        for relative_path, original in source_snapshot.items():
            if (project / relative_path).read_bytes() != original:
                raise AssertionError(f"CLI 修改了源码文件：{relative_path}")
        print(
            "符号上下文包 CLI 烟测通过：定义、真实引用、消歧、参数校验与源码只读均已验证。"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
