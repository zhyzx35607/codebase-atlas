"""通过真实 CLI 验证架构概览及其源码定位。"""

from __future__ import annotations

import html
import os
import re
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parents[2]
PROJECT = Path(__file__).resolve().parent / "project"
CLI = os.environ.get("ATLAS_EXECUTABLE")
CLI_COMMAND = [CLI] if CLI else [sys.executable, "-m", "atlas"]


class LinkCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.hrefs.extend(
                value for name, value in attrs if name == "href" and value
            )


def check_source_link(links: list[str], relative_path: str) -> None:
    expected = (PROJECT / relative_path).resolve()
    matching_lines: list[int] = []
    for href in links:
        target = urlparse(html.unescape(href))
        if target.scheme != "file" or Path(unquote(target.path)).resolve() != expected:
            continue
        match = re.fullmatch(r"L(\d+)", target.fragment)
        if match:
            matching_lines.append(int(match.group(1)))

    assert matching_lines, f"HTML 未提供 {relative_path} 的可定位源码链接"
    line_count = len(expected.read_text(encoding="utf-8").splitlines())
    assert all(1 <= line <= line_count for line in matching_lines), (
        f"{relative_path} 的源码链接行号超出文件范围：{matching_lines}"
    )


def main() -> None:
    if CLI and not Path(CLI).is_file():
        raise SystemExit(f"ATLAS_EXECUTABLE 指定的文件不存在：{CLI}")

    scratch = ROOT / ".tmp"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="architecture-report-", dir=scratch
    ) as directory:
        report_path = Path(directory) / "architecture-report.html"
        subprocess.run(
            [
                *CLI_COMMAND,
                "architecture-report",
                str(PROJECT),
                "--html",
                str(report_path),
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        document = report_path.read_text(encoding="utf-8")

    for expected in (
        "项目技术栈与关键依赖概览",
        "主要语言",
        "Python",
        "框架",
        "FastAPI",
        "依赖清单",
        "fastapi",
        "httpx",
        "uvicorn",
        "关键文件",
        "main.py",
    ):
        assert expected in document, f"HTML 概览缺少 {expected!r}"

    collector = LinkCollector()
    collector.feed(document)
    for path in (
        "main.py",
        "atlas_shop/app.py",
        "atlas_shop/routes.py",
        "atlas_shop/services/catalog.py",
    ):
        check_source_link(collector.hrefs, path)

    print("架构概览冒烟检查通过：技术栈、依赖清单和关键文件源码定位均符合预期。")


if __name__ == "__main__":
    main()
