from __future__ import annotations

import os
import subprocess
from html.parser import HTMLParser
from pathlib import Path

from codebase_atlas.cli import main


def _git(
    repository: Path,
    *arguments: str,
    author: str | None = None,
    date: str | None = None,
) -> str:
    environment = os.environ.copy()
    if author is not None:
        environment["GIT_AUTHOR_NAME"] = author
        environment["GIT_COMMITTER_NAME"] = author
        environment["GIT_AUTHOR_EMAIL"] = f"{author}@example.test"
        environment["GIT_COMMITTER_EMAIL"] = f"{author}@example.test"
    if date is not None:
        environment["GIT_AUTHOR_DATE"] = date
        environment["GIT_COMMITTER_DATE"] = date
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    )
    return result.stdout.strip()


class _ReportMarkup(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.has_select = False
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "select":
            self.has_select = True
        if tag == "a":
            self.links.extend(
                value for name, value in attrs if name == "href" and value
            )


def test_git_ownership_cli_generates_filtered_html_for_real_repository(
    tmp_path: Path, capsys
) -> None:
    repository = tmp_path / "project"
    repository.mkdir()
    subprocess.run(["git", "init", "-q", str(repository)], check=True)

    (repository / "src" / "payments").mkdir(parents=True)
    (repository / "src" / "catalog").mkdir(parents=True)

    (repository / "src" / "payments" / "tax.py").write_text(
        "def tax(price):\n    return price * 0.1\n", encoding="utf-8"
    )
    (repository / "src" / "catalog" / "retired.py").write_text(
        "LEGACY = True\n", encoding="utf-8"
    )
    _git(repository, "add", "src/payments/tax.py")
    _git(repository, "add", "src/catalog/retired.py")
    _git(
        repository,
        "commit",
        "-m",
        "新增税费计算",
        author="林青",
        date="2024-01-05T09:00:00+00:00",
    )

    (repository / "src" / "payments" / "tax.py").write_text(
        "def tax(price):\n    return price * 0.12\n", encoding="utf-8"
    )
    (repository / "src" / "catalog" / "retired.py").unlink()
    _git(repository, "add", "src/payments/tax.py")
    _git(repository, "add", "-u", "src/catalog/retired.py")
    _git(
        repository,
        "commit",
        "-m",
        "调整税率规则",
        author="周宁",
        date="2024-01-12T16:30:00+00:00",
    )

    (repository / "src" / "catalog" / "items.py").write_text(
        "ITEMS = ['茶']\n", encoding="utf-8"
    )
    _git(repository, "add", "src/catalog/items.py")
    _git(
        repository,
        "commit",
        "-m",
        "补充商品分类",
        author="陈宇",
        date="2024-01-20T11:15:00+00:00",
    )

    (repository / "src" / "payments" / "tax.py").write_text(
        "def tax(price):\n    return price * 0.08\n", encoding="utf-8"
    )
    _git(repository, "add", "src/payments/tax.py")
    _git(
        repository,
        "commit",
        "-m",
        "旧版税率调整",
        author="旧提交作者",
        date="2023-12-31T23:00:00+00:00",
    )

    report_path = tmp_path / "git-ownership.html"
    assert (
        main(
            [
                "git-ownership",
                str(repository),
                "--since",
                "2024-01-01",
                "--until",
                "2024-01-31",
                "--html",
                str(report_path),
            ]
        )
        == 0
    )

    terminal = capsys.readouterr().out
    assert "src/payments" in terminal
    assert "林青" in terminal
    assert "周宁" in terminal
    assert "2" in terminal
    assert "2024-01-12" in terminal
    assert "旧提交作者" not in terminal
    assert report_path.is_file()

    html = report_path.read_text(encoding="utf-8")
    markup = _ReportMarkup()
    markup.feed(html)
    assert markup.has_select
    assert "筛选" in html
    assert "src/payments" in html
    assert "src/catalog" in html
    assert "林青" in html and "周宁" in html and "陈宇" in html
    assert "新增税费计算" in html and "调整税率规则" in html
    assert "补充商品分类" in html
    assert "旧版税率调整" not in html
    assert any("tax.py" in href for href in markup.links)
    assert any("items.py" in href for href in markup.links)
    assert all("retired.py" not in href for href in markup.links)
    assert "src/catalog/retired.py" in html
    assert "addEventListener('change'" in html or 'addEventListener("change"' in html
