"""对已安装的 codebase-atlas CLI 做端到端符号调用检查。"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PROJECT = Path(__file__).resolve().parent / "project"
CLI = shutil.which("codebase-atlas") or str(
    Path(sys.executable).absolute().parent / "codebase-atlas"
)


def query(*selection: str) -> dict[str, Any]:
    if not Path(CLI).is_file():
        raise SystemExit(
            "未找到已安装的 codebase-atlas；请先运行 `uv pip install -e .`。"
        )
    result = subprocess.run(
        [
            CLI,
            "symbol-calls",
            str(PROJECT),
            *selection,
            "--depth",
            "2",
            "--format",
            "json",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def html_report(*selection: str) -> str:
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "symbol-calls.html"
        subprocess.run(
            [
                CLI,
                "symbol-calls",
                str(PROJECT),
                *selection,
                "--depth",
                "2",
                "--format",
                "html",
                "--out",
                str(output),
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        return output.read_text(encoding="utf-8")


def source_line(path: str, fragment: str) -> int:
    return next(
        number
        for number, text in enumerate(
            (PROJECT / path).read_text(encoding="utf-8").splitlines(), 1
        )
        if fragment in text
    )


def assert_source_link(document: str, path: str, line: int) -> None:
    target = (PROJECT / path).resolve().as_uri() + f"#L{line}"
    assert f'href="{target}"' in document, f"报告缺少源码跳转：{path}:{line}"


def assert_edge(
    report: dict[str, Any],
    direction: str,
    caller: str,
    callee: str,
    path: str,
    fragment: str,
) -> None:
    line = source_line(path, fragment)
    for edge in report[direction]:
        if (
            edge["caller"]["module"] + "." + edge["caller"]["qualname"] == caller
            and edge["callee"]["module"] + "." + edge["callee"]["qualname"] == callee
            and edge["path"] == path
            and edge["line"] == line
            and fragment in edge["source"]
            and edge["confidence"] == "static"
        ):
            return
    raise AssertionError(f"{caller} → {callee} 未出现在 {path}:{line} 的静态调用边中")


def main() -> None:
    assert_edge(
        query("--symbol", "sample_app.app.main"),
        "callees",
        "sample_app.app.main",
        "sample_app.app.build_order",
        "sample_app/app.py",
        "build_order(amount)",
    )

    billing = query("--symbol", "sample_app.billing.calculate_total")
    assert_edge(
        billing,
        "callers",
        "sample_app.app.main",
        "sample_app.billing.calculate_total",
        "sample_app/app.py",
        "total_for_order(order_amount)",
    )
    assert_edge(
        billing,
        "callees",
        "sample_app.billing.calculate_total",
        "sample_app.billing.normalize_amount",
        "sample_app/billing.py",
        "normalize_amount(amount)",
    )
    assert all(
        edge["callee"]["module"] != "sample_app.reporting"
        for edge in billing["callers"] + billing["callees"]
    ), "同名报表函数不能混入计费函数的调用边"

    billing_html = html_report("--symbol", "sample_app.billing.calculate_total")
    assert_source_link(
        billing_html,
        "sample_app/billing.py",
        source_line("sample_app/billing.py", "def calculate_total("),
    )
    assert_source_link(
        billing_html,
        "sample_app/app.py",
        source_line("sample_app/app.py", "def main("),
    )
    assert_source_link(
        billing_html,
        "sample_app/billing.py",
        source_line("sample_app/billing.py", "def normalize_amount("),
    )

    line = next(
        number
        for number, text in enumerate(
            (PROJECT / "sample_app/billing.py")
            .read_text(encoding="utf-8")
            .splitlines(),
            1,
        )
        if "def calculate_total(" in text
    )
    located = query("--file", "sample_app/billing.py", "--line", str(line))
    assert located["symbol"]["module"] == "sample_app.billing"

    reporting = query("--symbol", "sample_app.reporting.calculate_total")
    assert_edge(
        reporting,
        "callers",
        "sample_app.app.main",
        "sample_app.reporting.calculate_total",
        "sample_app/app.py",
        "total_for_report(charged)",
    )
    assert all(
        edge["callee"]["module"] != "sample_app.billing"
        for edge in reporting["callers"] + reporting["callees"]
    ), "同名计费函数不能混入报表函数的调用边"

    recursive = query("--symbol", "sample_app.billing.factorial")
    assert_edge(
        recursive,
        "callees",
        "sample_app.billing.factorial",
        "sample_app.billing.factorial",
        "sample_app/billing.py",
        "factorial(value - 1)",
    )
    assert len(recursive["callees"]) <= 2, "递归展开必须受查询深度限制"

    dynamic = query("--symbol", "sample_app.app.invoke_callback")
    assert any("callback(value)" in item["source"] for item in dynamic["unresolved"])
    assert not dynamic["callees"], "不得猜测动态回调的目标"

    ambiguous = query("--symbol", "sample_app.app.maybe_calculate")
    assert any(
        item["target"] == "calculate_total" and "多个同名目标" in item["reason"]
        for item in ambiguous["unresolved"]
    ), "未消歧的同名函数不能猜测目标"

    method = query("--symbol", "sample_app.app.Worker.dispatch")
    assert any(item["target"] == "self.execute" for item in method["unresolved"])
    assert not method["callees"], "复杂方法派发应标记为未解析"
    print(
        "符号调用冒烟检查通过：真实 CLI 查询、报告源码跳转、调用边和解析边界均符合预期。"
    )


if __name__ == "__main__":
    main()
