"""对已安装的 Atlas CLI 执行无调用者清单端到端冒烟检查。"""

from __future__ import annotations

import csv
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = Path(__file__).resolve().parent / "project"
CLI = (
    os.environ.get("ATLAS_EXECUTABLE")
    or shutil.which("atlas")
    or str(Path(sys.executable).absolute().parent / "atlas")
)


def run_scan(html: Path, csv_path: Path) -> str:
    if not Path(CLI).is_file():
        raise SystemExit("未找到已安装的 atlas；请先运行 `uv sync --dev`。")
    result = subprocess.run(
        [
            CLI,
            "dead-code-candidates",
            str(PROJECT),
            "--html",
            str(html),
            "--csv",
            str(csv_path),
        ],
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


def main() -> None:
    with tempfile.TemporaryDirectory() as directory:
        html_path = Path(directory) / "candidates.html"
        csv_path = Path(directory) / "candidates.csv"
        run_scan(html_path, csv_path)

        with csv_path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        by_symbol = {row["symbol"]: row for row in rows}
        assert "normalize_name" not in by_symbol, "有静态调用者的函数不能成为候选"
        assert "startup_label" not in by_symbol, "模块顶层调用的函数不能成为候选"
        assert "legacy_cache_key" in by_symbol, "应列出已知无调用者函数"
        assert "plugin_hook" in by_symbol, "公开入口也应列出供审阅"
        assert "handle_event" in by_symbol, "公开类方法也应列出供审阅"
        for public_name in ("plugin_hook", "handle_event"):
            assert "__all__ 公开导出" in by_symbol[public_name]["review_flags"]
            assert by_symbol[public_name]["status"] == "未发现调用者"

        for name, path, fragment in (
            ("legacy_cache_key", "sample_service/orphan.py", "def legacy_cache_key("),
            ("plugin_hook", "sample_service/public_api.py", "def plugin_hook("),
            ("handle_event", "sample_service/public_api.py", "def handle_event("),
        ):
            row = by_symbol[name]
            line = source_line(path, fragment)
            assert row["path"] == path
            assert int(row["line"]) == line
            assert row["status"] == "未发现调用者"
            if name in ("plugin_hook", "handle_event"):
                assert "__all__ 公开导出" in row["review_flags"]

        document = html_path.read_text(encoding="utf-8")
        assert 'href="candidates.csv"' in document, "HTML 报告应链接 CSV 导出"
        assert "__all__ 公开导出" in document, "HTML 应标出 __all__ 公开入口"
        for name, path, fragment in (
            (
                "legacy_cache_key",
                "sample_service/orphan.py",
                "def legacy_cache_key(",
            ),
            (
                "plugin_hook",
                "sample_service/public_api.py",
                "def plugin_hook(",
            ),
            (
                "handle_event",
                "sample_service/public_api.py",
                "def handle_event(",
            ),
        ):
            line = source_line(path, fragment)
            anchor = f"source-{list(by_symbol).index(name)}"
            source_uri = (PROJECT / path).resolve().as_uri() + f"#L{line}"
            source_text = (
                (PROJECT / path).read_text(encoding="utf-8").splitlines()[line - 1]
            )
            assert re.search(
                rf'<a href="#{re.escape(anchor)}">{re.escape(path)}:{line}</a>',
                document,
            ), f"HTML 报告缺少源码行链接：{path}:{line}"
            highlighted_line = (
                rf'<span class="source-line definition" id="{re.escape(anchor)}">'
                rf'<span class="line-number">\s*{line}</span> '
                rf"{re.escape(html.escape(source_text))}</span>"
            )
            assert re.search(highlighted_line, document), (
                f"HTML 报告未突出显示对应定义行：{path}:{line}"
            )
            assert f'href="{html.escape(source_uri, quote=True)}"' in document, (
                f"HTML 报告缺少原始源码 URI 和行号：{source_uri}"
            )
        assert "legacy_cache_key" in document
        assert "plugin_hook" in document
        assert "handle_event" in document
        assert "未发现调用者" in document

    print("无调用者候选冒烟检查通过：已核对调用关系过滤、源码行号和 HTML/CSV 导出。")


if __name__ == "__main__":
    main()
