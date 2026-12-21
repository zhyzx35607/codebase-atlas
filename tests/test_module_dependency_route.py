from __future__ import annotations

import io
import json
import subprocess
import sys
from contextlib import redirect_stdout
from itertools import pairwise
from pathlib import Path
from unittest.mock import patch

import pytest

from atlas.module_dependency_route import analyze

REPOSITORY = Path(__file__).resolve().parents[1]


def _create_project(root: Path) -> None:
    package = root / "app"
    package.mkdir(parents=True)
    modules = {
        "__init__.py": "",
        "source.py": "from .branch_one import relay\nfrom .branch_two import relay\n",
        "branch_one.py": "from .cycle_a import relay\n",
        "branch_two.py": "from .target import finish\n",
        "cycle_a.py": "from .cycle_b import relay\n",
        "cycle_b.py": "from .cycle_a import loop\nfrom .target import finish\n",
        "target.py": "def finish():\n    return None\n",
        "isolated.py": "def standalone():\n    return None\n",
    }
    for filename, source in modules.items():
        (package / filename).write_text(source, encoding="utf-8")


def _run(project: Path, source: str, target: str, *options: str):
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "module-route",
            str(project),
            source,
            target,
            *options,
        ],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=False,
    )


def test_module_route_resolves_module_ids_and_normalized_relative_paths(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)

    by_path = analyze(project, "./app\\source.py", "app/target.py")
    by_id = analyze(project, "app.source", "app.target")

    expected_path = ["app.source", "app.branch_two", "app.target"]
    assert by_path["path"] == expected_path
    assert by_id["path"] == expected_path
    assert [(edge["source"], edge["target"]) for edge in by_path["edges"]] == list(
        pairwise(expected_path)
    )
    assert by_path["edges"] == [
        {
            "source": "app.source",
            "target": "app.branch_two",
            "path": "app/source.py",
            "line": 2,
            "statement": "from .branch_two import relay",
            "references": [
                {
                    "path": "app/source.py",
                    "line": 2,
                    "statement": "from .branch_two import relay",
                }
            ],
        },
        {
            "source": "app.branch_two",
            "target": "app.target",
            "path": "app/branch_two.py",
            "line": 1,
            "statement": "from .target import finish",
            "references": [
                {
                    "path": "app/branch_two.py",
                    "line": 1,
                    "statement": "from .target import finish",
                }
            ],
        },
    ]


def test_module_route_handles_same_module_cycles_and_unreachable_target(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)

    same_module = analyze(project, "app.target", "./app\\target.py")
    assert same_module["path"] == ["app.target"]
    assert same_module["edges"] == []
    assert same_module["diagnostics"] == []

    cyclic = analyze(project, "app.cycle_a", "app.target")
    assert cyclic["path"] == ["app.cycle_a", "app.cycle_b", "app.target"]

    unreachable = analyze(project, "app.source", "app.isolated")
    assert unreachable["path"] == []
    assert unreachable["edges"] == []
    assert unreachable["diagnostics"] == [
        (
            "无路径：当前已分析范围内未找到从 app.source 到 app.isolated "
            "的静态导入依赖路径。分析范围仅覆盖可静态解析到项目内 Python 模块的导入。"
        )
    ]

    reverse = analyze(project, "app.target", "app.source")
    assert reverse["path"] == []
    assert reverse["edges"] == []
    assert reverse["diagnostics"] == [
        (
            "无路径：当前已分析范围内未找到从 app.target 到 app.source "
            "的静态导入依赖路径。分析范围仅覆盖可静态解析到项目内 Python 模块的导入。"
        )
    ]


def test_module_route_cli_formats_text_json_and_markdown(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)

    text_result = _run(project, "app.source", "app.target")
    assert text_result.returncode == 0, text_result.stderr
    assert "路径：app.source → app.branch_two → app.target" in text_result.stdout
    assert "关系类型：间接依赖" in text_result.stdout
    assert "总跳数：2" in text_result.stdout
    assert (
        "app.source → app.branch_two（app/source.py:2，"
        "from .branch_two import relay）" in text_result.stdout
    )
    assert "`app/source.py:2`" not in text_result.stdout

    json_result = _run(project, "app.source", "app.target", "--format", "json")
    assert json_result.returncode == 0, json_result.stderr
    report = json.loads(json_result.stdout)
    assert report["source"]["id"] == "app.source"
    assert report["target"]["id"] == "app.target"
    assert report["path"] == ["app.source", "app.branch_two", "app.target"]
    assert len(report["edges"]) == 2
    assert report["relationship"] == "indirect_dependency"
    assert report["hops"] == 2

    markdown_result = _run(
        project, "app.source", "app.target", "--format", "markdown"
    )
    assert markdown_result.returncode == 0, markdown_result.stderr
    assert "# 模块依赖路径阅读清单" in markdown_result.stdout
    assert "- 关系类型：间接依赖" in markdown_result.stdout
    assert "`app.source` → `app.branch_two`" in markdown_result.stdout
    assert "`app/source.py:2`" in markdown_result.stdout

    markdown_path = tmp_path / "阅读清单.md"
    written_markdown = _run(
        project,
        "app.source",
        "app.target",
        "--format",
        "markdown",
        "--out",
        str(markdown_path),
    )
    assert written_markdown.returncode == 0, written_markdown.stderr
    assert markdown_path.read_text(encoding="utf-8") == markdown_result.stdout

    direct_result = _run(project, "app.branch_two", "app.target", "--format", "json")
    assert direct_result.returncode == 0, direct_result.stderr
    direct_report = json.loads(direct_result.stdout)
    assert direct_report["relationship"] == "direct_dependency"
    assert direct_report["hops"] == 1

    unreachable_result = _run(project, "app.target", "app.source", "--format", "json")
    assert unreachable_result.returncode == 0, unreachable_result.stderr
    unreachable_report = json.loads(unreachable_result.stdout)
    assert unreachable_report["relationship"] == "no_path"
    assert unreachable_report["hops"] is None

    unreachable_text = _run(project, "app.target", "app.source")
    assert unreachable_text.returncode == 0, unreachable_text.stderr
    assert "关系类型：无路径" in unreachable_text.stdout
    assert "总跳数：无路径" in unreachable_text.stdout
    assert "当前已分析范围内未找到从 app.target 到 app.source" in unreachable_text.stdout


def test_module_route_keeps_all_reference_locations_for_each_hop(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    package = project / "app"
    package.mkdir(parents=True)
    modules = {
        "__init__.py": "",
        "source.py": "from .target import first\nfrom .target import second\n",
        "target.py": "first = 1\nsecond = 2\n",
    }
    for filename, source in modules.items():
        (package / filename).write_text(source, encoding="utf-8")

    report = analyze(project, "app.source", "app.target")
    assert report["edges"][0]["references"] == [
        {
            "path": "app/source.py",
            "line": 1,
            "statement": "from .target import first",
        },
        {
            "path": "app/source.py",
            "line": 2,
            "statement": "from .target import second",
        },
    ]

    result = _run(project, "app.source", "app.target", "--format", "markdown")
    assert result.returncode == 0, result.stderr
    assert "`app/source.py:1`" in result.stdout
    assert "`app/source.py:2`" in result.stdout


def test_module_route_chooses_stable_shortest_path(tmp_path: Path) -> None:
    project = tmp_path / "project"
    package = project / "app"
    package.mkdir(parents=True)
    modules = {
        "__init__.py": "",
        "source.py": "from .zeta import relay\nfrom .alpha import relay\n",
        "alpha.py": "from .target import finish\n",
        "zeta.py": "from .target import finish\n",
        "target.py": "def finish():\n    return None\n",
    }
    for filename, source in modules.items():
        (package / filename).write_text(source, encoding="utf-8")

    first = analyze(project, "app.source", "app.target")
    second = analyze(project, "app.source", "app.target")

    assert first["path"] == ["app.source", "app.alpha", "app.target"]
    assert second["path"] == first["path"]


def test_module_route_cli_rejects_unknown_selectors_with_candidates(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)

    missing_source = _run(project, "app.sourc", "app.target")
    assert missing_source.returncode != 0
    assert "未找到模块：app.sourc" in missing_source.stderr
    assert "app.source" in missing_source.stderr

    missing_target = _run(project, "app.source", "app.targt")
    assert missing_target.returncode != 0
    assert "未找到模块：app.targt" in missing_target.stderr
    assert "app.target" in missing_target.stderr


def test_module_route_keeps_dependency_without_source_line(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    index = {
        "modules": [
            {
                "id": "app.source",
                "name": "app.source",
                "path": "app/source.py",
                "language": "python",
                "imports": [{"resolved": True, "target": "app.target"}],
                "symbols": [],
            },
            {
                "id": "app.target",
                "name": "app.target",
                "path": "app/target.py",
                "language": "python",
                "imports": [],
                "symbols": [],
            },
        ]
    }

    with patch("atlas.module_dependency_route.index_project", return_value=index):
        report = analyze(project, "app.source", "app.target")

    assert report["path"] == ["app.source", "app.target"]
    assert report["edges"] == [
        {
            "source": "app.source",
            "target": "app.target",
            "path": "app/source.py",
            "line": None,
            "statement": "",
            "references": [
                {"path": "app/source.py", "line": None, "statement": ""}
            ],
        }
    ]

    with patch("atlas.module_dependency_route.index_project", return_value=index):
        from codebase_atlas.cli import main

        output = io.StringIO()
        with redirect_stdout(output):
            exit_code = main(["module-route", str(project), "app.source", "app.target"])

    assert exit_code == 0
    assert "app.source → app.target（app/source.py，行号不可用）" in output.getvalue()


def test_module_route_selectors_only_include_python_modules(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)
    rust_source = project / "src" / "lib.rs"
    rust_source.parent.mkdir()
    rust_source.write_text("pub fn native_entry() {}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="未找到模块：project"):
        analyze(project, "project", "app.target")
