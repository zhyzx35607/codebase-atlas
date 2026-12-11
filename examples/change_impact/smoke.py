#!/usr/bin/env python3

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

_EXAMPLE = Path(__file__).resolve().parent
_ROOT = _EXAMPLE.parents[1]


class _Links(HTMLParser):
    """Collect report anchors so the smoke check verifies real HTML navigation."""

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


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="change-impact-", dir=_EXAMPLE) as temp:
        temp_dir = Path(temp)
        repository = temp_dir / "repository"
        subprocess.run(
            ["sh", str(_EXAMPLE / "setup_git.sh"), str(repository)], check=True
        )
        report = temp_dir / "change-impact.html"
        environment = os.environ.copy()
        temporary_root = _ROOT / ".tmp"
        temporary_root.mkdir(exist_ok=True)
        environment["TMPDIR"] = str(temporary_root)
        result = subprocess.run(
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
            cwd=_ROOT,
            env=environment,
            check=True,
            capture_output=True,
            text=True,
        )

        for expected in (
            "calculate_discount",
            "shop.checkout.build_invoice",
            "shop.pricing",
            "shop.checkout",
        ):
            assert expected in result.stdout, f"terminal report misses {expected!r}"

        html = report.read_text(encoding="utf-8")
        links = _Links()
        links.feed(html)
        assert "#symbol-source-1" in links.hrefs
        assert "#caller-source-1-1" in links.hrefs
        assert "symbol-source-1" in links.ids
        assert "caller-source-1-1" in links.ids
        assert re.search(r"src/shop/checkout\.py:5", html)
        assert "calculate_discount(amount)" in html
        assert "src/shop/pricing.py:1" in html
        assert "file://" not in html
        print(
            "change-impact 冒烟验证通过：变更函数、直接调用者、模块摘要和 HTML 源码位置均已核对。"
        )


if __name__ == "__main__":
    main()
