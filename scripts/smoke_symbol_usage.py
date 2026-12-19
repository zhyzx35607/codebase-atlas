"""通过真实 Atlas CLI 冒烟检查符号使用位置及 Markdown 导出。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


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
            f"{' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _write_fixture(project: Path) -> None:
    package = project / "shop"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "pricing.py").write_text(
        "def calculate_total(amount):\n"
        "    return amount + 5\n"
        "\n"
        "class PriceBook:\n"
        "    pass\n",
        encoding="utf-8",
    )
    (package / "checkout.py").write_text(
        "from shop.pricing import calculate_total\n"
        "from shop.pricing import PriceBook\n"
        "\n"
        "def checkout(amount):\n"
        "    total = calculate_total(amount)\n"
        "    book = PriceBook()\n"
        "    return total\n",
        encoding="utf-8",
    )
    (package / "unrelated.py").write_text(
        "def apply_discount(amount):\n    return amount\n",
        encoding="utf-8",
    )


def _read_index(atlas: Path) -> dict[str, object]:
    index_path = atlas / "index.json"
    if not index_path.is_file():
        raise AssertionError(f"scan 没有生成索引：{index_path}")
    try:
        return json.loads(index_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise AssertionError(f"索引不是有效 JSON：{index_path}") from error


def _assert_index(index: dict[str, object]) -> None:
    symbols = index.get("symbols")
    if not isinstance(symbols, list):
        raise TypeError(f"索引没有符号列表：{index!r}")
    targets = [
        symbol
        for symbol in symbols
        if symbol.get("qualname") == "calculate_total"
        and symbol.get("path") == "shop/pricing.py"
    ]
    if len(targets) != 1:
        raise AssertionError(f"索引应恰有一个目标函数：{targets!r}")
    target = targets[0]
    if target.get("kind") != "function" or target.get("lineno") != 1:
        raise AssertionError(f"目标函数的索引类型或行号不正确：{target!r}")

    references = index.get("references")
    if not isinstance(references, list):
        raise TypeError(f"索引没有引用列表：{index!r}")
    call_sites = [
        reference
        for reference in references
        if reference.get("to") == target.get("id")
        and reference.get("path") == "shop/checkout.py"
        and reference.get("kind") == "call"
    ]
    if not any(reference.get("line") == 5 for reference in call_sites):
        raise AssertionError(f"索引没有记录第 5 行的目标调用：{call_sites!r}")

    class_targets = [
        symbol
        for symbol in symbols
        if symbol.get("qualname") == "PriceBook"
        and symbol.get("path") == "shop/pricing.py"
    ]
    if len(class_targets) != 1:
        raise AssertionError(f"索引应恰有一个目标类：{class_targets!r}")
    if class_targets[0].get("kind") != "class" or class_targets[0].get("lineno") != 4:
        raise AssertionError(f"目标类的索引类型或行号不正确：{class_targets[0]!r}")


def _assert_markdown(markdown: str, symbol: str, *locations: str) -> None:
    expected = (symbol, *locations)
    missing = [item for item in expected if item not in markdown]
    if missing:
        raise AssertionError(f"Markdown 缺少 {missing!r}：\n{markdown}")
    if "shop/unrelated.py" in markdown:
        raise AssertionError(f"Markdown 混入无关符号：\n{markdown}")


def _assert_missing_hint(output: str, query: str) -> None:
    if query not in output or not any(
        phrase in output for phrase in ("没有找到", "未找到", "没有匹配")
    ):
        raise AssertionError(f"无匹配查询没有给出清晰提示：\n{output}")


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-symbol-usage-", dir=temporary_root
    ) as temporary:
        temporary_path = Path(temporary)
        project = temporary_path / "project"
        project.mkdir()
        _write_fixture(project)

        atlas = temporary_path / "atlas"
        _run_cli("scan", str(project), "--out", str(atlas))
        _assert_index(_read_index(atlas))

        query = "calculate_total"
        markdown = _run_cli("symbol-usage", query, "--atlas", str(atlas)).stdout
        _assert_markdown(
            markdown,
            query,
            "shop/pricing.py:1",
            "shop/checkout.py:1",
            "shop/checkout.py:5",
        )

        class_query = "PriceBook"
        class_markdown = _run_cli(
            "symbol-usage", class_query, "--atlas", str(atlas)
        ).stdout
        _assert_markdown(
            class_markdown,
            class_query,
            "shop/pricing.py:4",
            "shop/checkout.py:2",
            "shop/checkout.py:6",
        )

        export = temporary_path / "reports" / "symbol-usage.md"
        _run_cli(
            "symbol-usage",
            query,
            "--atlas",
            str(atlas),
            "--output",
            str(export),
        )
        if not export.is_file():
            raise AssertionError(f"CLI 没有导出 Markdown 文件：{export}")
        exported_markdown = export.read_text(encoding="utf-8")
        _assert_markdown(
            exported_markdown,
            query,
            "shop/pricing.py:1",
            "shop/checkout.py:1",
            "shop/checkout.py:5",
        )
        if exported_markdown != markdown:
            raise AssertionError("Markdown 文件内容与默认 CLI 输出不一致")

        missing_query = "atlas_symbol_usage_missing_91d3c7"
        missing = _run_cli(
            "symbol-usage",
            missing_query,
            "--atlas",
            str(atlas),
            expected_returncode=0,
        )
        _assert_missing_hint(missing.stdout + missing.stderr, missing_query)

    print(
        "符号使用冒烟通过：真实索引、函数与类定义、跨文件引用行号、"
        "Markdown 导出和无匹配提示均已核对。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
