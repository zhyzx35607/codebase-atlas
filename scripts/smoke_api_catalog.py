"""端到端检查接口目录命令与 FastAPI 示例服务的静态信息。"""

from __future__ import annotations

import html.parser
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
EXAMPLE = REPOSITORY / "examples" / "api_catalog"


class _LinkParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-api-catalog-") as temporary:
        root = Path(temporary) / "service"
        shutil.copytree(EXAMPLE, root)
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "atlas",
                "api-catalog",
                "--root",
                str(root),
                "--base-url",
                "http://127.0.0.1:8103",
            ],
            cwd=REPOSITORY,
            check=True,
            capture_output=True,
            text=True,
        )
        report = root / "api-catalog.html"
        if not report.is_file():
            raise AssertionError("命令没有生成 api-catalog.html")

        terminal = result.stdout
        document = report.read_text(encoding="utf-8")
        expected_terminal = ("GET", "/api/books", "/api/books/{book_id}", "POST")
        for value in expected_terminal:
            if value not in terminal:
                raise AssertionError(f"终端目录缺少 {value!r}")
        for value in ("/api", "q", "limit", "book_id", "title", "author", "price"):
            if value not in document:
                raise AssertionError(f"HTML 目录缺少 {value!r}")
        if document.lower().count("curl") < 3:
            raise AssertionError("HTML 目录应为三个接口提供可编辑 curl 示例")

        links = _LinkParser()
        links.feed(document)
        if not any("main.py" in link for link in links.links):
            raise AssertionError("HTML 中没有指向示例源码的链接")
        if "待补充" not in document:
            raise AssertionError("HTML 应说明静态分析无法确定的字段需要补充")

    print("接口目录冒烟检查通过：3 个路由、源码链接、参数和请求体示例均已生成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
