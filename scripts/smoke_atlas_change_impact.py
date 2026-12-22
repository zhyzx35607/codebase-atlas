"""用真实 Git 提交和 Atlas CLI 验证 Python/Rust 改动影响报告。"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
EXAMPLE = REPOSITORY / "examples" / "change_impact"


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []
        self.ids: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name == "href" and value:
                self.hrefs.append(value)
            elif name == "id" and value:
                self.ids.append(value)


def _environment() -> dict[str, str]:
    environment = os.environ.copy()
    source = str(REPOSITORY / "src")
    current = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = os.pathsep.join(
        item for item in (source, current) if item
    )
    return environment


def _run(
    command: list[str], *, cwd: Path, environment: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=cwd,
        env=environment,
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


def _assert_contains(output: str, *expected: str) -> None:
    missing = [item for item in expected if item not in output]
    if missing:
        raise AssertionError(f"影响报告缺少 {missing!r}：\n{output}")


def _assert_html(report: Path) -> None:
    if not report.is_file():
        raise AssertionError(f"change-impact 没有生成 HTML 报告：{report}")
    html = report.read_text(encoding="utf-8")
    links = _Links()
    links.feed(html)
    _assert_contains(
        html,
        '<html lang="zh-CN">',
        "rust_project.pricing",
        "rust_project.checkout",
        "src/shop/pricing.py:1",
        "src/shop/checkout.py:5",
        "rust_project/src/pricing.rs:1",
        "rust_project/src/checkout.rs:4",
        "calculate_discount(amount)",
    )
    if "file://" in html:
        raise AssertionError("HTML 报告不应包含 file:// 链接")
    if not re.search(r"rust_project/src/checkout\.rs:4", html):
        raise AssertionError("HTML 报告缺少 Rust 调用位置")
    for anchor in ("#symbol-source-1", "#symbol-source-2"):
        if anchor not in links.hrefs:
            raise AssertionError(f"HTML 报告缺少源码导航：{anchor}")
    for anchor in ("symbol-source-1", "symbol-source-2"):
        if anchor not in links.ids:
            raise AssertionError(f"HTML 报告缺少源码锚点：{anchor}")
    caller_anchors = [
        item for item in links.hrefs if item.startswith("#caller-source-")
    ]
    if len(caller_anchors) != 2:
        raise AssertionError(f"HTML 报告应有两个调用者源码链接：{caller_anchors}")


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    temporary_root.mkdir(parents=True, exist_ok=True)
    environment = _environment()
    with tempfile.TemporaryDirectory(
        prefix="atlas-change-impact-", dir=temporary_root
    ) as temporary:
        root = Path(temporary)
        repository = root / "repository"
        _run(
            ["sh", str(EXAMPLE / "setup_git.sh"), str(repository)],
            cwd=REPOSITORY,
            environment=environment,
        )
        report = root / "change-impact.html"
        result = _run(
            [
                sys.executable,
                "-m",
                "atlas",
                "change-impact",
                "--repo",
                str(repository),
                "--base",
                "main",
                "--head",
                "feature",
                "--html",
                str(report),
            ],
            cwd=REPOSITORY,
            environment=environment,
        )

        _assert_contains(
            result.stdout,
            "Git 改动影响分析：repository（main → feature）",
            "M src/shop/pricing.py",
            "M rust_project/src/pricing.rs",
            "modified function：calculate_discount（src/shop/pricing.py:1）",
            "modified function：calculate_discount（rust_project/src/pricing.rs:1）",
            "调用者：shop.checkout.build_invoice（src/shop/checkout.py:5）",
            "调用者：rust_project.checkout.build_invoice（rust_project/src/checkout.rs:4）",
            "shop.pricing（src/shop/pricing.py）",
            "shop.checkout（src/shop/checkout.py）",
            "rust_project.pricing（rust_project/src/pricing.rs）",
            "rust_project.checkout（rust_project/src/checkout.rs）",
        )
        if "submit_invoice" in result.stdout:
            raise AssertionError("报告不应把间接调用者 submit_invoice 列为直接调用者")
        _assert_html(report)

    print(
        "Atlas 改动影响冒烟通过：已核对 Python/Rust 变更函数、直接调用者、模块摘要和 HTML 源码导航。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
