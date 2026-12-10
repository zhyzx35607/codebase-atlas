from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


class _HotspotReport(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.table: str | None = None
        self.row: list[str] | None = None
        self.row_count: int | None = None
        self.row_path: str | None = None
        self.rows: dict[str, list[tuple[str, int | None]]] = {
            "hotspots-files": [],
            "hotspots-modules": [],
        }
        self.links: dict[str, str] = {}
        self.file_counts: dict[str, int] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "table" and attributes.get("id") in self.rows:
            self.table = attributes["id"]
        elif tag == "tr" and self.table:
            self.row = []
            count = attributes.get("data-change-count")
            self.row_count = int(count) if count is not None else None
        elif tag == "a" and self.table == "hotspots-files":
            path = attributes.get("data-repo-path")
            href = attributes.get("href")
            if path and href:
                self.links[path] = href
                self.row_path = path

    def handle_data(self, data: str) -> None:
        if self.row is not None:
            self.row.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "tr" and self.table and self.row is not None:
            self.rows[self.table].append(
                (" ".join(" ".join(self.row).split()), self.row_count)
            )
            if self.row_path and self.row_count is not None:
                self.file_counts[self.row_path] = self.row_count
            self.row = None
            self.row_count = None
            self.row_path = None
        elif tag == "table" and self.table:
            self.table = None


def test_hotspots_cli_reports_real_git_frequency_and_source_links() -> None:
    workspace = Path(__file__).resolve().parents[1]
    repository = Path(tempfile.mkdtemp(prefix=".tmp-hotspots-smoke-", dir=workspace))
    try:
        _git(repository, "init", "-q")
        _git(repository, "config", "user.name", "Atlas Fixture")
        _git(repository, "config", "user.email", "fixture")

        checkout = repository / "src/payments/checkout.py"
        catalog = repository / "src/catalog/items.py"
        checkout.parent.mkdir(parents=True)
        catalog.parent.mkdir(parents=True)
        checkout.write_text("def total():\n    return 10\n", encoding="utf-8")
        catalog.write_text("def items():\n    return []\n", encoding="utf-8")
        _git(repository, "add", ".")
        _git(repository, "commit", "-qm", "初始化示例源码")

        checkout.write_text("def total():\n    return 12\n", encoding="utf-8")
        _git(repository, "add", "src/payments/checkout.py")
        _git(repository, "commit", "-qm", "调整结算金额")
        checkout.write_text("def total():\n    return 15\n", encoding="utf-8")
        _git(repository, "add", "src/payments/checkout.py")
        _git(repository, "commit", "-qm", "再次调整结算金额")
        catalog.write_text("def items():\n    return ['book']\n", encoding="utf-8")
        _git(repository, "add", "src/catalog/items.py")
        _git(repository, "commit", "-qm", "更新商品列表")

        report_path = repository / "hotspots.html"
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "atlas",
                "hotspots",
                "--repo",
                str(repository),
                "--range",
                "HEAD~3..HEAD",
                "--html",
                str(report_path),
            ],
            cwd=workspace,
            check=True,
            capture_output=True,
            text=True,
        )
        assert "热点" in result.stdout

        html = report_path.read_text(encoding="utf-8")
        report = _HotspotReport()
        report.feed(html)
        file_rows = [row for row, _ in report.rows["hotspots-files"]]
        module_rows = [row for row, _ in report.rows["hotspots-modules"]]

        assert set(report.links) == {"src/payments/checkout.py", "src/catalog/items.py"}
        assert file_rows.index(
            next(row for row in file_rows if "checkout.py" in row)
        ) < file_rows.index(next(row for row in file_rows if "items.py" in row))
        assert module_rows.index(
            next(row for row in module_rows if "payments" in row)
        ) < module_rows.index(next(row for row in module_rows if "catalog" in row))
        assert report.file_counts == {
            "src/payments/checkout.py": 2,
            "src/catalog/items.py": 1,
        }
        assert any("2" in row and "payments" in row for row in module_rows)
        assert any("1" in row and "catalog" in row for row in module_rows)
        assert 'data-sortable="true"' in html
        assert 'class="sort-button"' in html and 'data-type="number"' in html
        assert "button.addEventListener('click'" in html and "rows.sort(" in html

        for repository_path, href in report.links.items():
            parsed = urlsplit(href)
            if parsed.scheme == "file":
                target = Path(unquote(parsed.path))
            elif parsed.scheme:
                raise AssertionError(f"source link is not local: {href}")
            else:
                target = (report_path.parent / unquote(parsed.path)).resolve()
            assert target == (repository / repository_path).resolve()
            assert target.is_file()
    finally:
        shutil.rmtree(repository)
