from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


def test_architecture_diagram_cli_exports_indexed_cycles_at_selected_depths(
    tmp_path: Path,
) -> None:
    repository = Path(__file__).parents[1]
    example = repository / "examples" / "architecture_diagram" / "project"
    project = tmp_path / "project"
    shutil.copytree(example, project)
    atlas = tmp_path / "atlas-index"

    subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "scan",
            str(project),
            "--out",
            str(atlas),
        ],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    )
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
        subprocess.run(
            [
                sys.executable,
                "-m",
                "atlas",
                "architecture-diagram",
                str(atlas),
                "--depth",
                str(depth),
                "--out",
                str(output),
            ],
            cwd=repository,
            check=True,
            capture_output=True,
            text=True,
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
