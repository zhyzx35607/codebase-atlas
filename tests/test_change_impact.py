from __future__ import annotations

import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

_REPOSITORY = Path(__file__).resolve().parents[1]


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _sample_repository(path: Path) -> Path:
    path.mkdir()
    source = path / "src"
    source.mkdir()
    _git(path, "init", "-q")
    _git(path, "config", "user.name", "Atlas Fixture")
    _git(path, "config", "user.email", "fixture-at-invalid")
    (source / "pricing.py").write_text(
        "def calculate_discount(amount):\n    return amount * 0.1\n",
        encoding="utf-8",
    )
    (source / "checkout.py").write_text(
        "from pricing import calculate_discount\n"
        "\n"
        "def build_invoice(amount):\n"
        "    discount = calculate_discount(amount)\n"
        "    return amount - discount\n",
        encoding="utf-8",
    )
    _git(path, "add", "src/pricing.py", "src/checkout.py")
    _git(path, "commit", "-qm", "新增折扣计算与订单调用")
    return path


def _run_change_impact(*arguments: str) -> str:
    result = subprocess.run(
        [sys.executable, "-m", "atlas", "change-impact", *arguments],
        cwd=_REPOSITORY,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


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


def _assert_impact_summary(output: str) -> None:
    for expected in (
        "pricing.py",
        "calculate_discount",
        "src/pricing.py:1",
        "src/checkout.py",
        "build_invoice",
        "src/checkout.py:4",
        "模块",
        "pricing",
        "checkout",
    ):
        assert expected in output


def test_commit_change_impact_lists_functions_callers_and_html_sources(
    tmp_path: Path,
) -> None:
    repository = _sample_repository(tmp_path / "shop")
    base = _git(repository, "rev-parse", "HEAD")
    pricing = repository / "src" / "pricing.py"
    pricing.write_text(
        pricing.read_text(encoding="utf-8").replace("0.1", "0.2"),
        encoding="utf-8",
    )
    _git(repository, "add", "src/pricing.py")
    _git(repository, "commit", "-qm", "调整折扣比例")
    head = _git(repository, "rev-parse", "HEAD")
    html_path = tmp_path / "change-impact.html"

    terminal = _run_change_impact(
        "--repo",
        str(repository),
        "--base",
        base,
        "--head",
        head,
        "--html",
        str(html_path),
    )

    _assert_impact_summary(terminal)
    assert "调用者：checkout.build_invoice（src/checkout.py:4）" in terminal
    assert "pricing（src/pricing.py）" in terminal
    assert "checkout（src/checkout.py）" in terminal
    assert html_path.is_file()
    html = html_path.read_text(encoding="utf-8")
    _assert_impact_summary(html)
    assert "改动" in html or "影响" in html
    assert "checkout.build_invoice" in html
    assert "src/checkout.py:4" in html
    assert "<code>pricing</code>（src/pricing.py）" in html
    assert "<code>checkout</code>（src/checkout.py）" in html
    links = _Links()
    links.feed(html)
    assert "#caller-source-1-1" in links.hrefs
    assert "caller-source-1-1" in links.ids
    assert "src/pricing.py:1" in html and "src/checkout.py:4" in html
    assert "file://" not in html


def test_working_tree_change_impact_honors_file_filter(tmp_path: Path) -> None:
    repository = _sample_repository(tmp_path / "shop")
    (repository / "src" / "pricing.py").write_text(
        "def calculate_discount(amount):\n    return amount * 0.25\n",
        encoding="utf-8",
    )
    (repository / "notes.txt").write_text("unrelated local edit\n", encoding="utf-8")
    html_path = tmp_path / "working-tree-impact.html"
    all_changes_html = tmp_path / "all-working-tree-changes.html"

    all_changes = _run_change_impact(
        "--repo",
        str(repository),
        "--working-tree",
        "--html",
        str(all_changes_html),
    )
    assert "notes.txt" in all_changes
    assert "notes.txt" in all_changes_html.read_text(encoding="utf-8")

    terminal = _run_change_impact(
        "--repo",
        str(repository),
        "--working-tree",
        "--file",
        "src/sub/../pricing.py",
        "--html",
        str(html_path),
    )

    _assert_impact_summary(terminal)
    assert "M src/pricing.py" in terminal
    assert "notes.txt" not in terminal
    assert "notes.txt" not in html_path.read_text(encoding="utf-8")


def test_working_tree_change_impact_includes_untracked_functions(
    tmp_path: Path,
) -> None:
    repository = _sample_repository(tmp_path / "shop")
    (repository / "src" / "inventory.py").write_text(
        "def available(amount):\n    return amount > 0\n",
        encoding="utf-8",
    )
    (repository / "src" / "checkout.py").write_text(
        "from pricing import calculate_discount\n"
        "from inventory import available\n"
        "\n"
        "def build_invoice(amount):\n"
        "    if available(amount):\n"
        "        discount = calculate_discount(amount)\n"
        "        return amount - discount\n"
        "    return 0\n",
        encoding="utf-8",
    )

    terminal = _run_change_impact("--repo", str(repository), "--working-tree")

    assert "src/inventory.py" in terminal
    assert "available" in terminal
    assert "src/checkout.py:5" in terminal
    assert "build_invoice" in terminal
