"""Verify file dependencies through an isolated, freshly installed Atlas CLI."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
FIXTURE_PROJECT = REPOSITORY / "examples" / "file_dependencies" / "project"
REFERENCE_PROJECT = REPOSITORY / "examples" / "symbol_references" / "project"


def _run(
    command: list[str],
    *,
    cwd: Path,
    environment: dict[str, str],
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=cwd,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=240,
    )
    rendered = shlex.join(command)
    print(f"命令：{rendered}")
    print(f"退出码：{result.returncode}")
    for label, output in (("标准输出", result.stdout), ("标准错误", result.stderr)):
        if output.strip():
            for line in output.strip().splitlines()[:8]:
                print(f"{label}：{line}")
    if check and result.returncode:
        raise RuntimeError(
            f"命令失败：{rendered}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _assert_contains(output: str, *expected: str) -> None:
    missing = [item for item in expected if item not in output]
    if missing:
        raise AssertionError(f"输出缺少 {missing!r}：\n{output}")


def _assert_absent(output: str, *unexpected: str) -> None:
    present = [item for item in unexpected if item in output]
    if present:
        raise AssertionError(f"输出不应包含 {present!r}：\n{output}")


def main() -> int:
    temporary_parent = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
    temporary_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-file-dependencies-", dir=temporary_parent
    ) as temporary:
        root = Path(temporary)
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        environment.pop("PYTHONHOME", None)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["PYTHONNOUSERSITE"] = "1"
        environment["PIP_CACHE_DIR"] = str(root / "pip-cache")
        environment["UV_CACHE_DIR"] = str(root / "uv-cache")
        for variable in ("TMPDIR", "TEMP", "TMP"):
            environment[variable] = str(root)

        distribution = root / "wheelhouse"
        _run(
            ["uv", "build", "--out-dir", str(distribution)],
            cwd=REPOSITORY,
            environment=environment,
        )
        wheels = sorted(distribution.glob("codebase_atlas-*.whl"))
        if len(wheels) != 1:
            raise AssertionError(f"预期构建一个 wheel，实际找到：{wheels!r}")

        virtual_environment = root / "venv"
        _run(
            [sys.executable, "-m", "venv", str(virtual_environment)],
            cwd=root,
            environment=environment,
        )
        scripts = virtual_environment / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        atlas = scripts / ("atlas.exe" if os.name == "nt" else "atlas")
        _run(
            [
                str(python),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-input",
                "--no-cache-dir",
                str(wheels[0]),
            ],
            cwd=root,
            environment=environment,
        )
        if not atlas.is_file():
            raise AssertionError(f"安装后没有生成正式 atlas CLI 入口：{atlas}")

        if not FIXTURE_PROJECT.is_dir():
            raise AssertionError(f"文件依赖 fixture 不存在：{FIXTURE_PROJECT}")
        example_project = FIXTURE_PROJECT
        python_catalog = _run(
            [
                str(atlas),
                "file-deps",
                str(example_project),
                "python_shop/products/catalog.py",
            ],
            cwd=root,
            environment=environment,
        ).stdout
        _assert_contains(
            python_catalog,
            "文件：python_shop/products/catalog.py（语言：python）",
            "直接依赖（1）：",
            "python_shop.shared.currency（python_shop/shared/currency.py；语言：python；行号：1）",
            "被依赖（1）：",
            "python_shop.orders.checkout（python_shop/orders/checkout.py；语言：python；行号：1）",
        )
        _assert_absent(python_catalog, "python_shop.reports.catalog")

        rust_catalog = _run(
            [
                str(atlas),
                "file-deps",
                str(example_project),
                "rust_shop/src/inventory/catalog.rs",
            ],
            cwd=root,
            environment=environment,
        ).stdout
        _assert_contains(
            rust_catalog,
            "文件：rust_shop/src/inventory/catalog.rs（语言：rust）",
            "直接依赖（1）：",
            "rust_shop.support.money（rust_shop/src/support/money.rs；语言：rust；行号：1）",
            "被依赖（1）：",
            "rust_shop.orders.checkout（rust_shop/src/orders/checkout.rs；语言：rust；行号：1）",
        )
        _assert_absent(rust_catalog, "rust_shop.reports.catalog")

        same_name_example = _run(
            [
                str(atlas),
                "file-deps",
                str(example_project),
                "python_shop/reports/catalog.py",
            ],
            cwd=root,
            environment=environment,
        ).stdout
        _assert_contains(
            same_name_example,
            "文件：python_shop/reports/catalog.py（语言：python）",
            "被依赖（1）：",
            "python_shop.reports.render（python_shop/reports/render.py；语言：python；行号：1）",
        )
        _assert_absent(same_name_example, "python_shop.products.catalog")

        rust_same_name = _run(
            [
                str(atlas),
                "file-deps",
                str(example_project),
                "rust_shop/src/reports/catalog.rs",
            ],
            cwd=root,
            environment=environment,
        ).stdout
        _assert_contains(
            rust_same_name,
            "文件：rust_shop/src/reports/catalog.rs（语言：rust）",
            "直接依赖（0）：",
            "被依赖（0）：",
        )
        _assert_absent(rust_same_name, "rust_shop.inventory.catalog")

        independent_example = _run(
            [
                str(atlas),
                "file-deps",
                str(example_project),
                "rust_shop/src/independent.rs",
            ],
            cwd=root,
            environment=environment,
        ).stdout
        _assert_contains(
            independent_example,
            "文件：rust_shop/src/independent.rs（语言：rust）",
            "直接依赖（0）：",
            "被依赖（0）：",
        )
        _assert_absent(independent_example, "rust_shop.inventory.catalog")

        missing = _run(
            [str(atlas), "file-deps", str(example_project), "missing.py"],
            cwd=root,
            environment=environment,
            check=False,
        )
        if missing.returncode == 0:
            raise AssertionError(f"不存在的文件路径意外成功：\n{missing.stdout}")
        _assert_contains(missing.stderr, "未找到项目文件：missing.py")

        index = root / "fixture-atlas"
        _run(
            [str(atlas), "scan", str(example_project), "--out", str(index)],
            cwd=root,
            environment=environment,
        )
        symbol_output = _run(
            [
                str(atlas),
                "symbol-query",
                "checkout",
                "--atlas",
                str(index),
                "--kind",
                "function",
                "--exact",
                "--format",
                "json",
            ],
            cwd=root,
            environment=environment,
        ).stdout
        symbol_payload = json.loads(symbol_output)
        if symbol_payload.get("schema") != "codebase-atlas.symbol-query.v1":
            raise AssertionError(f"符号查询 JSON schema 不正确：{symbol_payload!r}")
        symbols = {
            result["path"]: result
            for result in symbol_payload["data"].get("results", [])
        }
        expected_symbols = {
            "python_shop/orders/checkout.py": (4, "python"),
            "rust_shop/src/orders/checkout.rs": (3, "rust"),
        }
        if set(symbols) != set(expected_symbols):
            raise AssertionError(f"同名 checkout 定义不正确：{symbols!r}")
        for path, (line, language) in expected_symbols.items():
            symbol = symbols[path]
            if symbol.get("line") != line or symbol.get("language") != language:
                raise AssertionError(f"符号定义信息不正确：{path}: {symbol!r}")

        reference_index = root / "reference-atlas"
        _run(
            [str(atlas), "scan", str(REFERENCE_PROJECT), "--out", str(reference_index)],
            cwd=root,
            environment=environment,
        )
        python_usage = _run(
            [
                str(atlas),
                "symbol-usage",
                "total_price",
                "--atlas",
                str(reference_index),
            ],
            cwd=root,
            environment=environment,
        ).stdout
        _assert_contains(
            python_usage,
            "# 符号引用报告：total_price",
            "定义位置：`python_shop/pricing.py:1`（语言：Python）",
            "**import**",
            "python_shop/checkout.py:1",
            "**call**",
            "python_shop/checkout.py:5",
        )
        rust_usage = _run(
            [
                str(atlas),
                "symbol-usage",
                "score_items",
                "--atlas",
                str(reference_index),
            ],
            cwd=root,
            environment=environment,
        ).stdout
        _assert_contains(
            rust_usage,
            "# 符号引用报告：score_items",
            "定义位置：`rust_shop/src/pricing.rs:1`（语言：Rust）",
            "**import**",
            "rust_shop/src/main.rs:3",
            "**call**",
            "rust_shop/src/main.rs:6",
        )

    print(
        "已安装 CLI 文件依赖冒烟通过：Python/Rust 双向关系、源码行号、"
        "同名与独立文件、不存在路径及 Python/Rust 符号定义和引用回归均正确。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
