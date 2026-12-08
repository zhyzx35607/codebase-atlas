from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("fixture", "language"),
    [
        ("architecture_demo", "python"),
        ("impact_report/sample_app/rust", "rust"),
    ],
)
def test_graph_entrypoint_exports_offline_filterable_source_links(
    tmp_path: Path, fixture: str, language: str
) -> None:
    repository = Path(__file__).parents[1]
    root = repository / "examples" / fixture
    json_path = tmp_path / "graph.json"
    html_path = tmp_path / "offline" / "graph.html"

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "graph",
            "--root",
            str(root),
            "--json",
            str(json_path),
            "--html",
            str(html_path),
        ],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    )

    assert "模块依赖图：" in result.stdout
    graph = json.loads(json_path.read_text(encoding="utf-8"))
    assert graph["nodes"]
    assert {node["language"] for node in graph["nodes"]} == {language}
    assert all((root / node["path"]).is_file() for node in graph["nodes"])

    html = html_path.read_text(encoding="utf-8")
    data = json.loads(
        html.split('<script id="diagram-data" type="application/json">', 1)[1].split(
            "</script>", 1
        )[0]
    )
    assert (html_path.parent / data.pop("source_root")).resolve() == root
    assert data == graph
    assert "<script src=" not in html and 'href="https://' not in html
    assert all(
        f'id="{control}"' in html for control in ("directory-filter", "language-filter")
    )
    assert "filter.addEventListener('change', applyFilter)" in html
    assert "node.addEventListener('click'" in html
    assert "link.href = sourceHref(node, symbol)" in html
    assert "return path + '#L'" in html
