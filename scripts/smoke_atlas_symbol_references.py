"""通过真实 Atlas CLI 冒烟检查混合 Python/Rust 符号引用。"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
PROJECT = REPOSITORY / "examples" / "symbol_references" / "project"


def _cli_command() -> list[str]:
    if (REPOSITORY / "src" / "codebase_atlas" / "__main__.py").is_file():
        return [sys.executable, "-m", "codebase_atlas"]
    return [sys.executable, "-m", "atlas"]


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
    command = _cli_command() + list(arguments)
    environment = _environment()
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    print(
        f"$ PYTHONPATH={shlex.quote(environment['PYTHONPATH'])} {shlex.join(command)}"
    )
    if result.stdout:
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    if result.stderr:
        print("[stderr]")
        print(result.stderr, end="" if result.stderr.endswith("\n") else "\n")
    if result.returncode != expected_returncode:
        raise RuntimeError(
            f"命令返回状态码 {result.returncode}，预期为 {expected_returncode}："
            f"{' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _assert_usage_report(
    output: str,
    *,
    symbol: str,
    language: str,
    definition: str,
    usages: tuple[tuple[str, str], ...],
) -> None:
    expected_definition = f"定义位置：`{definition}`（语言：{language}）"
    if f"# 符号引用报告：{symbol}" not in output:
        raise AssertionError(f"报告没有查询目标 {symbol!r}：\n{output}")
    if expected_definition not in output:
        raise AssertionError(
            f"{symbol} 的定义路径、行号或语言不正确；"
            f"预期 {expected_definition!r}：\n{output}"
        )

    usage_lines = [line for line in output.splitlines() if line.startswith("- **")]
    if len(usage_lines) != len(usages):
        raise AssertionError(
            f"{symbol} 应有 {len(usages)} 条导入/调用引用，实际为 "
            f"{len(usage_lines)}：\n{output}"
        )
    for kind, location in usages:
        expected_usage = f"- **{kind}**"
        expected_location = f"位置 `{location}`（语言：{language}）"
        if not any(
            line.startswith(expected_usage) and expected_location in line
            for line in usage_lines
        ):
            raise AssertionError(
                f"{symbol} 缺少 {language} {kind} 位置 {location}：\n{output}"
            )


def _assert_missing_hint(output: str, query: str) -> None:
    if query not in output or not any(
        phrase in output for phrase in ("没有找到", "未找到", "没有匹配")
    ):
        raise AssertionError(f"无匹配查询没有给出清晰提示：\n{output}")


def main() -> int:
    if not PROJECT.is_dir():
        raise FileNotFoundError(f"示例项目不存在：{PROJECT}")

    temporary_root = Path(
        os.environ.get("TMPDIR") or tempfile.gettempdir()
    ).expanduser()
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-symbol-references-", dir=temporary_root
    ) as temporary:
        atlas = Path(temporary) / "index"
        _run_cli("scan", str(PROJECT), "--out", str(atlas))

        python_report = _run_cli(
            "symbol-usage", "total_price", "--atlas", str(atlas)
        ).stdout
        _assert_usage_report(
            python_report,
            symbol="total_price",
            language="Python",
            definition="python_shop/pricing.py:1",
            usages=(
                ("import", "python_shop/checkout.py:1"),
                ("call", "python_shop/checkout.py:5"),
            ),
        )

        rust_report = _run_cli(
            "symbol-usage", "score_items", "--atlas", str(atlas)
        ).stdout
        _assert_usage_report(
            rust_report,
            symbol="score_items",
            language="Rust",
            definition="rust_shop/src/pricing.rs:1",
            usages=(
                ("import", "rust_shop/src/main.rs:3"),
                ("call", "rust_shop/src/main.rs:6"),
            ),
        )

        missing_query = "atlas_symbol_references_missing_91d3c7"
        missing = _run_cli("symbol-usage", missing_query, "--atlas", str(atlas))
        _assert_missing_hint(missing.stdout + missing.stderr, missing_query)

    print(
        "Atlas 符号引用冒烟通过：Python/Rust 定义和引用的语言、路径、"
        "行号以及无匹配提示均已核对；临时索引已清理。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
