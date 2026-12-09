#!/usr/bin/env python3

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

_EXAMPLE = Path(__file__).resolve().parent
_ROOT = _EXAMPLE.parents[1]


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
        assert re.search(
            r'href="#caller-source-\d+-\d+">src/shop/checkout\.py:5</a>', html
        )
        assert "calculate_discount(amount)" in html
        print(
            "change-impact 冒烟验证通过：变更函数、直接调用者、模块摘要和 HTML 源码位置均已核对。"
        )


if __name__ == "__main__":
    main()
