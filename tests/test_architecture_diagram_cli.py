from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from atlas.architecture_diagram import render_mermaid


def _run_cli(
    repository: Path, *arguments: str | Path, check: bool = True
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "atlas", *(str(argument) for argument in arguments)],
        cwd=repository,
        check=check,
        capture_output=True,
        text=True,
    )


def test_directory_cycles_created_by_aggregation_are_marked() -> None:
    graph = {
        "nodes": [
            {"id": "alpha.first", "path": "alpha/first.py"},
            {"id": "alpha.second", "path": "alpha/second.py"},
            {"id": "beta.first", "path": "beta/first.py"},
            {"id": "beta.second", "path": "beta/second.py"},
        ],
        "edges": [
            {"source": "alpha.first", "target": "beta.first"},
            {"source": "beta.second", "target": "alpha.second"},
        ],
    }

    diagram = render_mermaid(graph)

    assert "directory_0 -->|循环依赖，1 项引用| directory_1" in diagram
    assert "directory_1 -->|循环依赖，1 项引用| directory_0" in diagram
    assert "class directory_0,directory_1 cyclic;" in diagram


def test_architecture_diagram_cli_exports_indexed_cycles_at_selected_depths(
    tmp_path: Path,
) -> None:
    repository = Path(__file__).parents[1]
    example = repository / "examples" / "architecture_diagram" / "project"
    project = tmp_path / "project"
    shutil.copytree(example, project)
    atlas = tmp_path / "atlas-index"

    _run_cli(repository, "scan", project, "--out", atlas)
    index = json.loads((atlas / "index.json").read_text(encoding="utf-8"))
    dependencies = {
        (edge["source"], edge["target"]) for edge in index["architecture"]["edges"]
    }
    assert {
        ("frontend.api", "backend.worker"),
        ("backend.worker", "frontend.api"),
    } <= dependencies

    shutil.rmtree(project)
    outputs = {}
    for depth in (1, 2):
        output = tmp_path / f"architecture-depth-{depth}.mmd"
        _run_cli(
            repository,
            "architecture-diagram",
            atlas,
            "--depth",
            str(depth),
            "--out",
            output,
        )
        outputs[depth] = output.read_text(encoding="utf-8")

    shallow, detailed = outputs[1], outputs[2]
    assert "flowchart LR\n" in shallow and "flowchart LR\n" in detailed
    assert "backend/internal" not in shallow
    assert '"backend（4 个模块）"' in shallow
    assert '"frontend（2 个模块）"' in shallow
    assert '"backend/internal（2 个模块）"' in detailed
    assert '"frontend（2 个模块）"' in detailed
    assert shallow.count("循环依赖，") == detailed.count("循环依赖，") == 2
    assert "-->" in shallow and "-->" in detailed
    assert "directory_0 -->|循环依赖，2 项引用| directory_1" in shallow
    assert "directory_1 -->|循环依赖，2 项引用| directory_0" in shallow
    assert "directory_0 -->|2 项引用| directory_1" in detailed
    assert "directory_0 -->|循环依赖，2 项引用| directory_2" in detailed
    assert "directory_2 -->|循环依赖，2 项引用| directory_0" in detailed

    for diagram in outputs.values():
        lines = [line.strip() for line in diagram.splitlines() if line.strip()]
        assert lines[0] == "flowchart LR"
        node_ids = set(
            re.findall(
                r'^\s*([A-Za-z_][A-Za-z_0-9]*)\["[^\"]*"\]$',
                diagram,
                re.MULTILINE,
            )
        )
        edge_ids = re.findall(
            r"^\s*([A-Za-z_][A-Za-z_0-9]*) -->\|[^|]+\| "
            r"([A-Za-z_][A-Za-z_0-9]*)$",
            diagram,
            re.MULTILINE,
        )
        assert node_ids
        assert all(
            source in node_ids and target in node_ids for source, target in edge_ids
        )
        class_ids = re.findall(r"^  class (.+) cyclic;$", diagram, re.MULTILINE)
        assert all(set(class_line.split(",")) <= node_ids for class_line in class_ids)
        styled_edges = {
            int(index)
            for index in re.findall(r"^  linkStyle (\d+) .+;$", diagram, re.MULTILINE)
        }
        assert styled_edges <= set(range(len(edge_ids)))
        patterns = (
            re.compile(r'[A-Za-z_][A-Za-z_0-9]*\["[^"]*"\]'),
            re.compile(
                r"[A-Za-z_][A-Za-z_0-9]* -->\|[^|]+\| "
                r"[A-Za-z_][A-Za-z_0-9]*"
            ),
            re.compile(r"classDef cyclic .+;"),
            re.compile(
                r"class [A-Za-z_][A-Za-z_0-9]*(?:,[A-Za-z_][A-Za-z_0-9]*)* cyclic;"
            ),
            re.compile(r"linkStyle \d+ .+;"),
        )
        assert all(
            line.startswith("%% ")
            or any(pattern.fullmatch(line) for pattern in patterns)
            for line in lines[1:]
        )


def test_architecture_diagram_cli_filters_directory_boundaries(
    tmp_path: Path,
) -> None:
    repository = Path(__file__).parents[1]
    example = repository / "examples" / "architecture_diagram" / "project"
    project = tmp_path / "project"
    shutil.copytree(example, project)
    sibling = project / "backend_extra"
    sibling.mkdir()
    (sibling / "__init__.py").write_text("", encoding="utf-8")
    (sibling / "only.py").write_text("def run():\n    return None\n", encoding="utf-8")
    atlas = tmp_path / "atlas-index"

    _run_cli(repository, "scan", project, "--out", atlas)
    index = json.loads((atlas / "index.json").read_text(encoding="utf-8"))
    graph = index["architecture"]
    assert any(node["path"] == "backend_extra/only.py" for node in graph["nodes"])
    shutil.rmtree(project)

    output = tmp_path / "backend.mmd"
    _run_cli(
        repository,
        "architecture-diagram",
        atlas,
        "--directory",
        "backend",
        "--depth",
        "2",
        "--out",
        output,
    )

    diagram = output.read_text(encoding="utf-8")
    nodes = dict(
        re.findall(
            r'^\s*([A-Za-z_][A-Za-z_0-9]*)\["([^\"]*)"\]$',
            diagram,
            re.MULTILINE,
        )
    )
    edges = re.findall(
        r"^\s*([A-Za-z_][A-Za-z_0-9]*) -->\|[^|]+\| "
        r"([A-Za-z_][A-Za-z_0-9]*)$",
        diagram,
        re.MULTILINE,
    )
    assert set(nodes.values()) == {
        "backend（2 个模块）",
        "backend/internal（2 个模块）",
    }
    assert "backend_extra" not in diagram
    assert edges
    assert all(source in nodes and target in nodes for source, target in edges)
    assert {(nodes[source], nodes[target]) for source, target in edges} == {
        ("backend（2 个模块）", "backend/internal（2 个模块）")
    }

    missing_directory = _run_cli(
        repository,
        "architecture-diagram",
        atlas,
        "--directory",
        "missing",
        "--out",
        tmp_path / "missing.mmd",
        check=False,
    )
    assert missing_directory.returncode != 0
    assert "没有匹配到已索引模块" in missing_directory.stderr
