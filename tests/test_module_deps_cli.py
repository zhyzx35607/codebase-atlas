from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).parents[1]


def _create_project(root: Path) -> None:
    package = root / "app"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "start.py").write_text(
        "from app.store import read\n"
        "import app.pricing\n"
        "\n"
        "def run():\n"
        "    return read()\n",
        encoding="utf-8",
    )
    (package / "store.py").write_text(
        "import app.storage\n\ndef read():\n    return app.storage.load()\n",
        encoding="utf-8",
    )
    (package / "storage.py").write_text(
        "def load():\n    return None\n", encoding="utf-8"
    )
    (package / "pricing.py").write_text(
        "def price():\n    return 1\n", encoding="utf-8"
    )


def _run(project: Path, module: str, *options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "atlas", "module-deps", str(project), module, *options],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=False,
    )


def test_module_deps_text_accepts_project_relative_path_and_only_direct_edges(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)

    result = _run(project, "./app\\start.py")

    assert result.returncode == 0, result.stderr
    assert "模块：app.start（app/start.py）" in result.stdout
    assert "直接依赖（2）：" in result.stdout
    assert "app.store（app/store.py；调用、导入，2 处）" in result.stdout
    assert "app.pricing（app/pricing.py；导入，1 处）" in result.stdout
    assert "app.storage" not in result.stdout


def test_module_deps_mermaid_arrows_point_from_module_to_dependencies(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)
    output = tmp_path / "dependencies.mmd"

    result = _run(
        project,
        "app.start",
        "--format",
        "mermaid",
        "--out",
        str(output),
    )

    assert result.returncode == 0, result.stderr
    diagram = output.read_text(encoding="utf-8")
    node_ids = dict(re.findall(r'^\s*(n\d+)\["([^"]+)"\]', diagram, re.MULTILINE))
    arrows = set(re.findall(r"^\s*(n\d+) --> (n\d+)\s*$", diagram, re.MULTILINE))
    id_by_name = {name: node_id for node_id, name in node_ids.items()}
    assert arrows == {
        (id_by_name["app.start"], id_by_name["app.store"]),
        (id_by_name["app.start"], id_by_name["app.pricing"]),
    }
    assert "app.storage" not in diagram


def test_module_deps_reports_empty_dependencies_and_unknown_module_candidates(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)

    empty = _run(project, "app.pricing")
    assert empty.returncode == 0, empty.stderr
    assert "直接依赖（0）：" in empty.stdout
    assert "无已解析的项目内直接依赖" in empty.stdout

    missing = _run(project, "app.strat")
    assert missing.returncode != 0
    assert "未找到模块：app.strat" in missing.stderr
    assert "app.start" in missing.stderr


@pytest.mark.parametrize("output_format", ["text", "mermaid"])
def test_module_deps_reports_source_parse_failures(
    tmp_path: Path, output_format: str
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)
    (project / "app" / "broken.py").write_text("def broken(:\n", encoding="utf-8")
    options = ("--format", "mermaid") if output_format == "mermaid" else ()

    result = _run(project, "app.start", *options)

    assert result.returncode == 0, result.stderr
    assert "依赖图未完整分析" in result.stderr
    assert "app/broken.py" in result.stderr
    assert "SyntaxError" in result.stderr
    if output_format == "mermaid":
        assert result.stdout.startswith("flowchart LR\n")
    else:
        assert "模块：app.start（app/start.py）" in result.stdout
