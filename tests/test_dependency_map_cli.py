from __future__ import annotations

import json
import re
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from atlas.dependency_map import render_mermaid

REPOSITORY = Path(__file__).parents[1]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    project = tmp_path / "sample_app"
    package = project / "sample_app"
    package.mkdir(parents=True)
    for module in ("__init__", "cache", "storage"):
        (package / f"{module}.py").write_text("", encoding="utf-8")
    (package / "api.py").write_text(
        "from sample_app.catalog import get_item\n"
        "import sample_app.cache\n"
        "import unavailable_library\n"
        "\ndef item():\n    return get_item()\n",
        encoding="utf-8",
    )
    (package / "catalog.py").write_text(
        "import sample_app.cache\n"
        "import sample_app.storage\n"
        "def get_item():\n    return {'name': 'Atlas'}\n",
        encoding="utf-8",
    )
    return project


def _run(project: Path, *options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "atlas", "dependency-map", str(project), *options],
        cwd=REPOSITORY,
        check=False,
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    "output_options",
    [(), ("--format", "html", "--out"), ("--html",)],
    ids=["default", "out", "legacy-html"],
)
def test_dependency_map_cli_creates_clickable_source_linked_html(
    tmp_path: Path, project: Path, output_options: tuple[str, ...]
) -> None:
    if output_options:
        html_path = tmp_path / "reports" / "dependencies.html"
        result = _run(project, *output_options, str(html_path))
    else:
        html_path = project / ".atlas" / "dependency-map.html"
        result = _run(project)

    assert result.returncode == 0, result.stderr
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


def test_dependency_map_cli_exports_full_mermaid_graph(
    tmp_path: Path, project: Path
) -> None:
    result = _run(project, "--format", "mermaid")

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    diagram = result.stdout
    assert diagram.startswith("flowchart LR\n")
    assert not (project / ".atlas").exists()
    module_ids = {}
    labels = {}
    for node_id, label in re.findall(
        r'^\s*(n\d+)\["([^"]+)"\]$', diagram, re.MULTILINE
    ):
        module, _, details = label.partition(" · ")
        module_ids[node_id] = module
        labels[module] = details
    no_dependencies = "无已解析的项目内直接依赖"
    assert labels == {
        "sample_app": f"直接依赖 0 · 被依赖 0 · {no_dependencies}",
        "sample_app.api": "直接依赖 2 · 被依赖 0",
        "sample_app.cache": f"直接依赖 0 · 被依赖 2 · {no_dependencies}",
        "sample_app.catalog": "直接依赖 2 · 被依赖 1",
        "sample_app.storage": f"直接依赖 0 · 被依赖 1 · {no_dependencies}",
    }
    arrows = re.findall(r"^\s*(n\d+) --> (n\d+)$", diagram, re.MULTILINE)
    assert sorted(
        (module_ids[source], module_ids[target]) for source, target in arrows
    ) == [
        ("sample_app.api", "sample_app.cache"),
        ("sample_app.api", "sample_app.catalog"),
        ("sample_app.catalog", "sample_app.cache"),
        ("sample_app.catalog", "sample_app.storage"),
    ]

    output = tmp_path / "reports" / "dependencies.mmd"
    result = _run(project, "--format", "mermaid", "--out", str(output))

    assert result.returncode == 0, result.stderr
    assert output.read_text(encoding="utf-8") == diagram
    assert "flowchart" not in result.stdout


def test_dependency_map_cli_reports_empty_project_in_mermaid(tmp_path: Path) -> None:
    result = _run(tmp_path, "--format", "mermaid")

    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("flowchart LR\n")
    assert "未识别到可分析的 Python 或 Rust 模块" in result.stdout
    assert "-->" not in result.stdout


@pytest.mark.parametrize("output_format", ["mermaid", "html"])
def test_dependency_map_cli_reports_source_parse_failures(
    tmp_path: Path, project: Path, output_format: str
) -> None:
    broken_file = project / "sample_app" / "broken.py"
    broken_file.write_text("def broken(:\n", encoding="utf-8")
    options = (
        ("--format", "mermaid")
        if output_format == "mermaid"
        else ("--format", "html", "--out", str(tmp_path / "dependencies.html"))
    )

    result = _run(project, *options)

    assert result.returncode == 0, result.stderr
    assert "依赖图未完整分析" in result.stderr
    assert "sample_app/broken.py" in result.stderr
    assert "SyntaxError" in result.stderr


@pytest.mark.parametrize("mermaid", [True, False], ids=["mermaid-html", "out-html"])
def test_dependency_map_cli_rejects_conflicting_options_before_scanning(
    tmp_path: Path, mermaid: bool
) -> None:
    output = tmp_path / "dependencies.html"
    options = (
        ("--format", "mermaid") if mermaid else ("--out", str(tmp_path / "other.html"))
    )
    result = _run(tmp_path / "missing", *options, "--html", str(output))

    assert result.returncode == 2, result.stderr
    diagnostic = result.stderr.splitlines()[-1]
    assert "--html" in diagnostic and "--out" in diagnostic
    assert not output.exists()


def test_dependency_map_renderer_escapes_labels_and_counts_distinct_neighbors() -> None:
    source = 'pkg.source"<&>'
    target = "pkg.target"
    graph = {
        "nodes": [{"id": source, "name": "source"}, {"id": target, "name": "target"}],
        "edges": [
            {"source": source, "target": target, "kinds": ["import"], "count": 2},
            {"source": source, "target": target, "kinds": ["call"], "count": 1},
        ],
        "clusters": [{"name": 'pkg"<&>', "nodes": [source, target]}],
    }
    original = deepcopy(graph)

    diagram = render_mermaid(graph)

    assert '["pkg&quot;&lt;&amp;&gt;"]' in diagram
    assert '["pkg.source&quot;&lt;&amp;&gt; · 直接依赖 1 · 被依赖 0"]' in diagram
    assert "pkg.target · 直接依赖 0 · 被依赖 1" in diagram
    assert graph == original
