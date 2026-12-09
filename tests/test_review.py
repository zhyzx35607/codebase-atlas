import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

from codebase_atlas.review_risk import analyze


class ReportLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = {}
        self.sections = {}
        self.anchor = None
        self.section = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.section = attrs["id"]
            self.sections[self.section] = []
        if tag == "a":
            self.anchor = attrs["href"].removeprefix("#")

    def handle_data(self, data):
        if self.anchor and data.strip():
            self.links[self.section, data.strip()] = self.anchor
        if self.section:
            self.sections[self.section].append(data)

    def handle_endtag(self, tag):
        if tag == "a":
            self.anchor = None


def test_review_cli_links_changed_symbols_to_call_sites(tmp_path):
    repo = tmp_path / "shop"
    fixture = Path(__file__).parents[1] / "examples" / "sample-project"
    shutil.copytree(fixture, repo, ignore=shutil.ignore_patterns(".git", "__pycache__"))
    subprocess.run(["sh", repo / "setup_git.sh"], check=True)
    # Compare named commits while the working tree is on the other branch and dirty.
    subprocess.run(["git", "-C", repo, "switch", "--quiet", "main"], check=True)
    (repo / "sample_shop" / "api.py").write_text("", encoding="utf-8")
    html = tmp_path / "review.html"
    markdown = tmp_path / "checklist.md"
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "review",
            "--repo",
            repo,
            "--base",
            "main",
            "--head",
            "feature",
            "--html",
            html,
            "--markdown",
            markdown,
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    links = ReportLinks()
    links.feed(html.read_text(encoding="utf-8"))
    assert set(links.links.values()) <= links.sections.keys()
    checkout = links.links["changed-files", "checkout"]
    for name, call_site in (
        ("place_order", "checkout(item_id, quantity)"),
        ("quote_order", "checkout(item_id, 1)"),
    ):
        target = links.links[checkout, f"sample_shop.api.{name}"]
        assert call_site in "".join(links.sections[target])
    assert "checkout" in run.stdout and "apply_coupon" in run.stdout
    assert "Public API  sample_shop.api.checkout" in run.stdout
    assert "tests/test_checkout.py" in run.stdout and "place_order" in run.stdout
    checklist = markdown.read_text(encoding="utf-8").strip()
    assert "- [ ] " in checklist and "checkout" in checklist and checklist in run.stdout

    # Reverse the comparison: deleted functions still have callers in the base revision.
    reverse = analyze(repo, "feature", "main")
    removed = next(r for r in reverse["risks"] if r["symbol"]["change"] == "deleted")
    assert removed["symbol"]["name"] == "apply_coupon" and removed["missing_tests"]
    assert [caller["qualname"] for caller in removed["callers"]] == ["checkout"]


def test_review_follows_package_exports_for_a_decorator_change(tmp_path):
    package = tmp_path / "src" / "shop"
    package.mkdir(parents=True)
    core = package / "_prices.py"
    core.write_text(
        "from functools import lru_cache\n@lru_cache(8)\ndef price():\n    return 10\n",
        encoding="utf-8",
    )
    (package / "__init__.py").write_text(
        "from ._prices import price as quote\n__all__ = ['quote']\n", encoding="utf-8"
    )
    (package / "api.py").write_text(
        "from shop import quote\ndef cart():\n    return quote() + quote()\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "--quiet", "-b", "main", tmp_path], check=True)

    def commit(message):
        subprocess.run(["git", "-C", tmp_path, "add", "."], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                tmp_path,
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@localhost",
                "commit",
                "--quiet",
                "-m",
                message,
            ],
            check=True,
        )

    commit("Expose quote")
    core.write_text(
        core.read_text(encoding="utf-8").replace("cache(8)", "cache(16)"),
        encoding="utf-8",
    )
    (tmp_path / "NOTES.md").write_text("Increase the quote cache.\n", encoding="utf-8")
    commit("Increase cache size")

    report = analyze(tmp_path, "HEAD^", "HEAD")
    assert {f["path"] for f in report["files"]} == {"src/shop/_prices.py", "NOTES.md"}
    (risk,) = report["risks"]
    assert risk["symbol"]["name"] == "price" and risk["symbol"]["change"] == "modified"
    assert "shop.quote" in risk["entry_points"] and risk["missing_tests"]
    assert [c["qualname"] for c in risk["callers"]] == ["cart"]
