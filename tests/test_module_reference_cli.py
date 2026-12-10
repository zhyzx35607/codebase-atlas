from __future__ import annotations

import os
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path


class _SourceLinks(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []
        self.ids: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "a":
            href = attributes.get("href")
            if href:
                self.hrefs.append(href)
        if element_id := attributes.get("id"):
            self.ids.add(element_id)


def test_module_reference_cli_writes_public_api_and_source_line_links(
    tmp_path: Path,
) -> None:
    repository = Path(__file__).resolve().parents[1]
    project = tmp_path / "sample_project"
    package = project / "shop"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "models.py").write_text(
        "class Product:\n"
        "    sku: str\n"
        "    price: float\n"
        "\n"
        "    def label(self, region: str = 'zh-CN') -> str:\n"
        "        return f'{self.sku} ({region})'\n",
        encoding="utf-8",
    )
    source_path = package / "catalog.py"
    source_path.write_text(
        "from .models import Product\n"
        "\n"
        "__all__ = ['Product', 'lookup_product']\n"
        "\n"
        "def lookup_product(sku: str, warehouse: str = 'main') -> Product | None:\n"
        "    return None\n"
        "\n"
        "def _internal_helper():\n"
        "    return None\n",
        encoding="utf-8",
    )
    output = tmp_path / "reports" / "catalog-reference.html"
    environment = os.environ.copy()
    source_root = str(repository / "src")
    environment["PYTHONPATH"] = os.pathsep.join(
        part for part in (source_root, environment.get("PYTHONPATH", "")) if part
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "codebase_atlas",
            "module-reference",
            str(project),
            "shop.catalog",
            "--html",
            str(output),
        ],
        cwd=repository,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )

    html = output.read_text(encoding="utf-8")
    assert "已生成" in result.stdout
    assert "Product" in html and "lookup_product" in html and "label" in html
    assert "sku" in html and "warehouse" in html and "region" in html
    assert "<h3><code>_internal_helper" not in html

    links = _SourceLinks()
    links.feed(html)
    source_link = next(href for href in links.hrefs if href.startswith("#source-"))
    target = source_link.removeprefix("#")
    assert target.endswith("-1")
    assert target in links.ids
    assert f'id="{target}"' in html and "class Product:" in html
    method_line = next(
        href
        for href in links.hrefs
        if href.startswith("#source-") and href.endswith("-5")
    )
    assert method_line.removeprefix("#") in links.ids
