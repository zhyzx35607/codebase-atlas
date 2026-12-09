from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def test_dependency_map_cli_creates_clickable_source_linked_html(
    tmp_path: Path,
) -> None:
    repository = Path(__file__).parents[1]
    project = tmp_path / "sample_app"
    package = project / "sample_app"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "api.py").write_text(
        "from sample_app.catalog import get_item\n\ndef item():\n    return get_item()\n",
        encoding="utf-8",
    )
    (package / "catalog.py").write_text(
        "def get_item():\n    return {'name': 'Atlas'}\n", encoding="utf-8"
    )
    html_path = tmp_path / "reports" / "dependencies.html"

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "dependency-map",
            str(project),
            "--html",
            str(html_path),
        ],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    )

    assert "模块依赖图：" in result.stdout
    html = html_path.read_text(encoding="utf-8")
    graph = json.loads(
        html.split('<script id="diagram-data" type="application/json">', 1)[1].split(
            "</script>", 1
        )[0]
    )
    assert (html_path.parent / graph.pop("source_root")).resolve() == project.resolve()
    module_ids = {node["id"] for node in graph["nodes"]}
    assert {"sample_app.api", "sample_app.catalog"} <= module_ids
    dependency = next(
        edge
        for edge in graph["edges"]
        if edge["source"] == "sample_app.api" and edge["target"] == "sample_app.catalog"
    )
    assert "import" in dependency["kinds"]
    assert 'id="source-link"' in html
    assert "link.href = sourceHref(node, symbol)" in html
    assert "return path + '#L'" in html
