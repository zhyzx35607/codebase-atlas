from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from atlas.module_cycle_reading_list import analyze, render_markdown, render_text
from codebase_atlas.indexer import index_project

REPOSITORY = Path(__file__).resolve().parents[1]


def _write(root: Path, relative_path: str, contents: str) -> None:
    target = root / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(contents, encoding="utf-8")


def _create_project(root: Path) -> None:
    modules = {
        "app/__init__.py": "",
        "app/selected.py": (
            "from .alpha import run\n"
            "from .gamma import run\n"
            "from .path_one import run\n"
        ),
        "app/alpha.py": "from .beta import run\n",
        "app/beta.py": "from .selected import finish\n",
        "app/gamma.py": "from .selected import finish\n",
        "app/path_one.py": "from .path_two import finish\n",
        "app/path_two.py": "def finish():\n    return None\n",
        "app/unrelated_one.py": "from .unrelated_two import finish\n",
        "app/unrelated_two.py": "from .unrelated_one import finish\n",
    }
    for relative_path, contents in modules.items():
        _write(root, relative_path, contents)


def _run(project: Path, module: str, *options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "module-cycles",
            str(project),
            module,
            *options,
        ],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=False,
    )


def test_module_cycles_lists_only_deterministic_closed_cycles_through_module(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    _create_project(project)

    report = analyze(project, "app.selected")
    repeated = analyze(project, "app.selected")
    selected_by_path = analyze(project, "app/selected.py")

    expected_cycles = [
        ["app.selected", "app.alpha", "app.beta", "app.selected"],
        ["app.selected", "app.gamma", "app.selected"],
    ]
    assert [cycle["modules"] for cycle in report["cycles"]] == expected_cycles
    assert repeated["cycles"] == report["cycles"]
    assert selected_by_path == report
    assert report["module"]["id"] == "app.selected"
    assert report["module"]["path"] == "app/selected.py"
    assert report["analyzed_languages"] == ["python"]
    assert "Python 和 Rust" in report["static_boundary"]
    assert "动态导入、反射、外部依赖和运行时关系不在范围内" in report["static_boundary"]
    assert report["truncated"] is False
    for cycle in report["cycles"]:
        assert cycle["modules"][0] == cycle["modules"][-1] == "app.selected"
        assert len(cycle["modules"]) == len(set(cycle["modules"][:-1])) + 1
        assert [(edge["source"], edge["target"]) for edge in cycle["edges"]] == list(
            zip(cycle["modules"], cycle["modules"][1:])
        )

    assert report["cycles"][0]["edges"][0] == {
        "source": "app.selected",
        "target": "app.alpha",
        "kinds": ["import"],
        "count": 1,
        "locations": [{"kind": "import", "path": "app/selected.py", "line": 1}],
    }
    all_modules = {module for cycle in report["cycles"] for module in cycle["modules"]}
    assert "app.path_one" not in all_modules
    assert "app.path_two" not in all_modules
    assert "app.unrelated_one" not in all_modules
    assert "app.unrelated_two" not in all_modules

    expected_path = "app.selected → app.alpha → app.beta → app.selected"
    expected_evidence = (
        "app.selected → app.alpha（导入，1 项；位置：app/selected.py:1）"
    )
    for rendered in (render_text(report), render_markdown(report)):
        assert expected_path in rendered
        assert expected_evidence in rendered


def test_module_cycles_preserves_edge_with_missing_source_line(tmp_path: Path) -> None:
    project = tmp_path / "project"
    _create_project(project)
    index = index_project(project)
    selected = next(
        module for module in index["modules"] if module["id"] == "app.selected"
    )
    alpha_import = next(
        imported
        for imported in selected["imports"]
        if imported["target"] == "app.alpha"
    )
    del alpha_import["line"]

    with patch("atlas.module_cycle_reading_list.index_project", return_value=index):
        report = analyze(project, "app.selected")

    edge = report["cycles"][0]["edges"][0]
    assert edge["source"] == "app.selected"
    assert edge["target"] == "app.alpha"
    assert edge["locations"] == [
        {"kind": "import", "path": "app/selected.py", "line": None}
    ]
    assert "app/selected.py:行号不可用" in render_text(report)


def test_module_cycles_renders_unavailable_source_location(tmp_path: Path) -> None:
    project = tmp_path / "project"
    _create_project(project)
    report = analyze(project, "app.selected")
    report["cycles"][0]["edges"][0]["locations"] = [
        {"kind": "import", "path": None, "line": None}
    ]

    for rendered in (render_text(report), render_markdown(report)):
        assert "app.selected → app.alpha" in rendered
        assert "位置：源码位置不可用" in rendered


def test_module_cycles_reports_no_cycle_for_nonclosing_path(tmp_path: Path) -> None:
    project = tmp_path / "project"
    _create_project(project)

    report = analyze(project, "app.path_one")

    assert report["cycles"] == []
    assert report["truncated"] is False
    markdown = render_markdown(report)
    assert "未发现经过 app.path_one 并回到该模块的依赖循环。" in markdown


def test_module_cycles_limit_marks_truncated_results(tmp_path: Path) -> None:
    project = tmp_path / "project"
    _create_project(project)

    report = analyze(project, "app.selected", limit=1)

    assert report["limit"] == 1
    assert report["truncated"] is True
    assert [cycle["modules"] for cycle in report["cycles"]] == [
        ["app.selected", "app.alpha", "app.beta", "app.selected"]
    ]
    markdown = render_markdown(report)
    assert "结果已截断：最多显示 1 个循环。" in markdown

    complete = analyze(project, "app.selected", limit=2)
    assert len(complete["cycles"]) == 2
    assert complete["truncated"] is False


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_module_cycles_rejects_invalid_limit(tmp_path: Path, limit: object) -> None:
    with pytest.raises(ValueError, match="limit 必须是大于 0 的整数"):
        analyze(tmp_path, "app.selected", limit=limit)


def test_module_cycles_cli_text_and_invalid_selector(tmp_path: Path) -> None:
    project = tmp_path / "project"
    _create_project(project)

    result = _run(project, "app.selected", "--format", "text")
    assert result.returncode == 0, result.stderr
    assert result.stdout == render_text(analyze(project, "app.selected"))
    assert "app.selected → app.alpha → app.beta → app.selected" in result.stdout
    assert (
        "app.selected → app.alpha（导入，1 项；位置：app/selected.py:1）"
        in result.stdout
    )
    assert "app.selected → app.gamma → app.selected" in result.stdout
    assert "app.path_one" not in result.stdout
    assert "app.unrelated_one" not in result.stdout

    missing = _run(project, "app.selecte", "--format", "text")
    assert missing.returncode != 0
    assert "未找到模块：app.selecte" in missing.stderr
    assert "app.selected" in missing.stderr


@pytest.mark.parametrize("project_kind", ["missing", "file"])
def test_module_cycles_cli_rejects_invalid_project_in_chinese(
    tmp_path: Path, project_kind: str
) -> None:
    project = tmp_path / "project"
    if project_kind == "file":
        project.write_text("not a directory\n", encoding="utf-8")

    result = _run(project, "app.selected")

    assert result.returncode != 0
    assert f"项目目录不存在或不是目录：{project}" in result.stderr
    assert "Traceback" not in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (("--limit", "0"), "参数 --limit：必须为正整数"),
        (("--format", "json"), "参数 --format：无效选项：'json'"),
    ],
)
def test_module_cycles_cli_rejects_invalid_options_in_chinese(
    tmp_path: Path, options: tuple[str, ...], message: str
) -> None:
    project = tmp_path / "project"
    _create_project(project)

    result = _run(project, "app.selected", *options)

    assert result.returncode != 0
    assert message in result.stderr
    assert "Traceback" not in result.stderr
    assert result.stdout == ""


def test_module_cycles_cli_writes_markdown_output(tmp_path: Path) -> None:
    project = tmp_path / "project"
    _create_project(project)
    output = tmp_path / "reports" / "cycles.md"
    original_files = {
        path.relative_to(project): path.read_bytes()
        for path in project.rglob("*")
        if path.is_file()
    }

    result = _run(
        project,
        "app.selected",
        "--format",
        "markdown",
        "--out",
        str(output),
    )

    assert result.returncode == 0, result.stderr
    assert output.is_file()
    assert "已写入" in result.stdout
    markdown = output.read_text(encoding="utf-8")
    assert markdown == render_markdown(analyze(project, "app.selected"))
    assert markdown.startswith("# 模块循环阅读清单\n")
    assert "循环路径：app.selected → app.alpha → app.beta → app.selected" in markdown
    assert "app/selected.py:1" in markdown
    assert original_files == {
        path.relative_to(project): path.read_bytes()
        for path in project.rglob("*")
        if path.is_file()
    }


def test_module_cycles_cli_rejects_output_inside_project(tmp_path: Path) -> None:
    project = tmp_path / "project"
    _create_project(project)
    output = project / "report.md"

    result = _run(project, "app.selected", "--out", str(output))

    assert result.returncode != 0
    assert "报告输出路径必须位于被分析项目目录之外" in result.stderr
    assert not output.exists()
