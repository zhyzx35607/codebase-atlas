from __future__ import annotations

import json
import os
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

from atlas.impact_report import analyze


class _ReportLinks(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.hrefs.extend(
                value for name, value in attrs if name == "href" and value
            )


def test_symbol_first_impact_uses_git_root_from_nested_directory(
    tmp_path: Path,
) -> None:
    repository = Path(__file__).parents[1]
    project = tmp_path / "project"
    package = project / "app"
    nested = package / "nested"
    nested.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (nested / "__init__.py").write_text("", encoding="utf-8")
    (package / "core.py").write_text(
        "def selected():\n    return 1\n", encoding="utf-8"
    )
    (package / "api.py").write_text(
        "from .core import selected\n\ndef caller():\n    return selected()\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "--quiet", project], check=True)

    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(repository)
    result = subprocess.run(
        [sys.executable, "-m", "atlas", "impact", "selected"],
        cwd=nested,
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    )

    assert "app/core.py" in result.stdout
    assert "app/api.py" in result.stdout


def test_real_index_and_impact_report_walkthrough(tmp_path: Path) -> None:
    repository = Path(__file__).parents[1]
    fixture = repository / "examples/impact_report/sample_app"
    index = tmp_path / "atlas-index"
    html_path = tmp_path / "impact.html"

    indexed = subprocess.run(
        [sys.executable, "-m", "atlas", "scan", str(fixture), "--out", str(index)],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "已索引" in indexed.stdout
    index_data = json.loads((index / "index.json").read_text(encoding="utf-8"))
    assert any(symbol["name"] == "CheckoutService" for symbol in index_data["symbols"])
    assert any(symbol["name"] == "rust_total" for symbol in index_data["symbols"])

    report = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "impact",
            "CheckoutService",
            "--root",
            str(fixture),
            "--depth",
            "2",
        ],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    for expected in (
        "ExpressCheckoutService",
        "checkout_endpoint",
        "POST /checkout",
        "test_checkout.py",
        "pricing.py",
        "worker.py",
    ):
        assert expected in report

    one_hop = analyze(fixture, "CheckoutService", depth=1)
    two_hops = analyze(fixture, "CheckoutService", depth=2)
    assert not any(item["path"].endswith("worker.py") for item in one_hop["importers"])
    assert any(
        item["path"].endswith("worker.py") and item["depth"] == 2
        for item in two_hops["importers"]
    )
    production = analyze(fixture, "CheckoutService", depth=2, scope="production")
    tests = analyze(fixture, "CheckoutService", depth=2, scope="tests")
    assert not any(item["path"].startswith("tests/") for item in production["callers"])
    assert all(item["path"].startswith("tests/") for item in tests["callers"])

    subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "impact",
            "CheckoutService",
            "--root",
            str(fixture),
            "--depth",
            "2",
            "--format",
            "html",
            "--output",
            str(html_path),
        ],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    )

    # Opening and parsing the generated standalone report verifies rendered links,
    # rather than only checking that the CLI created a file.
    html = html_path.read_text(encoding="utf-8")
    links = _ReportLinks()
    links.feed(html)
    assert "checkout_endpoint" in html
    assert "test_checkout.py" in html
    assert any("web.py#L" in href for href in links.hrefs)

    rust = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "impact",
            "rust_total",
            "--root",
            str(fixture),
            "--format",
            "json",
        ],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    rust_report = json.loads(rust)
    assert rust_report["symbol"]["name"] == "rust_total"
    assert rust_report["symbol"]["language"] == "rust"
    assert rust_report["symbol"]["path"].endswith("rust/src/lib.rs")
    assert [item["name"] for item in rust_report["callees"]] == ["subtotal"]
