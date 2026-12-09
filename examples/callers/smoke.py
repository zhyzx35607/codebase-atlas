"""对已安装的 Atlas CLI 做端到端调用者检查。"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = Path(__file__).resolve().parent / "project"
TARGET = "sample_store.pricing.calculate_discount"
CLI = (
    os.environ.get("ATLAS_EXECUTABLE")
    or shutil.which("atlas")
    or str(Path(sys.executable).absolute().parent / "atlas")
)


def run_callers(*selection: str, html: Path | None = None, depth: int = 3) -> str:
    if not Path(CLI).is_file():
        raise SystemExit("未找到已安装的 atlas；请先运行 `uv pip install -e .`。")
    command = [CLI, "callers", str(PROJECT), *selection, "--depth", str(depth)]
    if html is not None:
        command.extend(["--html", str(html)])
    result = subprocess.run(
        command,
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def source_line(path: str, fragment: str) -> int:
    return next(
        number
        for number, text in enumerate(
            (PROJECT / path).read_text(encoding="utf-8").splitlines(), 1
        )
        if fragment in text
    )


def assert_call(output: str, path: str, fragment: str, caller: str) -> None:
    line = source_line(path, fragment)
    for expected in (f"{path}:{line}", fragment, caller):
        assert expected in output, f"调用结果缺少 {expected!r}：{path}:{line}"


def assert_source_link(document: str, path: str, fragment: str) -> None:
    line = source_line(path, fragment)
    target = (PROJECT / path).resolve().as_uri() + f"#L{line}"
    assert target in document, f"HTML 报告缺少源码跳转：{path}:{line}"


def main() -> None:
    # 示例项目本身可运行，并经过同一条跨文件调用链返回正确结果。
    example = subprocess.run(
        [sys.executable, "-m", "sample_store"],
        cwd=PROJECT,
        check=True,
        capture_output=True,
        text=True,
    )
    assert example.stdout.strip() == "900"

    # 指定符号，验证直接调用以及继续向上两层的别名调用链。
    depth_three = run_callers("--symbol", TARGET, depth=3)
    assert_call(
        depth_three,
        "sample_store/checkout.py",
        "discount_for_order(subtotal, rate)",
        "build_invoice",
    )
    assert_call(
        depth_three,
        "sample_store/orders.py",
        "make_invoice(subtotal, rate)",
        "submit_order",
    )
    assert_call(
        depth_three,
        "sample_store/api.py",
        "submit(subtotal, rate)",
        "checkout_route",
    )
    assert "reporting.py" not in depth_three, "同名报表函数不能混入定价函数的调用链"

    # 动态回调应留在未解析项中，不能伪装成已确认的调用关系。
    dynamic = run_callers("--symbol", "sample_store.callbacks.invoke")
    assert "动态调用" in dynamic and "callback(subtotal)" in dynamic

    # 深度按距目标的调用边数计算：第 2 层不应出现第 3 层入口。
    depth_two = run_callers("--symbol", TARGET, depth=2)
    assert "build_invoice" in depth_two and "submit_order" in depth_two
    assert "checkout_route" not in depth_two, "深度限制应排除第 3 层调用者"

    # 文件和行号方式应选中同一目标，终端结果仍带文件、行号与代码片段。
    target_line = source_line("sample_store/pricing.py", "def calculate_discount(")
    by_location = run_callers(
        "--file", "sample_store/pricing.py", "--line", str(target_line), depth=3
    )
    assert_call(
        by_location,
        "sample_store/checkout.py",
        "discount_for_order(subtotal, rate)",
        "build_invoice",
    )

    # 离线报告的每个调用点都能跳到真实源码行；目标与调用边界也有源码链接。
    with tempfile.TemporaryDirectory() as directory:
        report_path = Path(directory) / "callers.html"
        run_callers("--symbol", TARGET, html=report_path, depth=3)
        document = report_path.read_text(encoding="utf-8")
    for path, fragment in (
        ("sample_store/pricing.py", "def calculate_discount("),
        ("sample_store/checkout.py", "discount_for_order(subtotal, rate)"),
        ("sample_store/orders.py", "make_invoice(subtotal, rate)"),
        ("sample_store/api.py", "submit(subtotal, rate)"),
    ):
        assert_source_link(document, path, fragment)
        assert fragment in document, f"HTML 报告缺少调用源码片段：{fragment}"
    assert "查看调用方源码片段" in document
    assert "查看被调用函数片段" in document
    assert "reporting.py" not in document, "HTML 调用链混入同名报表函数"

    with tempfile.TemporaryDirectory() as directory:
        report_path = Path(directory) / "dynamic-callers.html"
        run_callers(
            "--symbol", "sample_store.callbacks.invoke", html=report_path
        )
        dynamic_document = report_path.read_text(encoding="utf-8")
    assert "动态或未解析调用" in dynamic_document
    assert "动态调用" in dynamic_document

    help_result = subprocess.run(
        [CLI, "callers", "--help"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "查找 Python 函数的调用者" in help_result.stdout
    assert "目标函数" in help_result.stdout or "目标" in help_result.stdout

    print(
        "调用者冒烟检查通过：CLI 查询、深度限制、同名隔离、动态调用标注和 HTML 源码链接均符合预期。"
    )


if __name__ == "__main__":
    main()
