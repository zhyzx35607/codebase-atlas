from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from codebase_atlas.cli import main
from codebase_atlas.focused_map import analyze, render_markdown
from codebase_atlas.indexer import scan

MODULES = {
    "app.entry",
    "app.left.common",
    "app.right.common",
    "app.cycle_a",
    "app.cycle_b",
    "app.shared",
    "app.consumer",
    "app.isolated",
}


def _write(project: Path, relative_path: str, contents: str) -> None:
    path = project / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents, encoding="utf-8")


@pytest.fixture
def indexed_project(tmp_path: Path) -> tuple[Path, Path]:
    project = tmp_path / "focused-project"
    _write(project, "app/__init__.py", "")
    _write(
        project,
        "app/entry.py",
        "from app.left.common import value as left_value\n"
        "from app.right.common import value as right_value\n"
        "from app.cycle_a import value as cycle_value\n\n"
        "def run():\n"
        "    return left_value() + right_value() + cycle_value()\n",
    )
    _write(project, "app/left/__init__.py", "")
    _write(
        project,
        "app/left/common.py",
        "from app.shared import value\n\ndef value():\n    return 'left'\n",
    )
    _write(project, "app/right/__init__.py", "")
    _write(
        project,
        "app/right/common.py",
        "from app.shared import value\n\ndef value():\n    return 'right'\n",
    )
    _write(
        project,
        "app/cycle_a.py",
        "from app.cycle_b import value\n\ndef value():\n    return value()\n",
    )
    _write(
        project,
        "app/cycle_b.py",
        "from app.cycle_a import value\n"
        "from app.shared import value as shared_value\n\n"
        "def value():\n"
        "    return shared_value()\n",
    )
    _write(
        project,
        "app/shared.py",
        "def value():\n    return 'shared'\n",
    )
    _write(
        project,
        "app/consumer.py",
        "from app.shared import value\n\ndef consume():\n    return value()\n",
    )
    _write(
        project,
        "app/isolated.py",
        "def standalone():\n    return None\n",
    )
    atlas = tmp_path / "atlas-index"
    scan(project, atlas)
    return project, atlas


def _diagram(report: dict[str, object]) -> str:
    return render_markdown(report)


def _node_labels(markdown: str) -> dict[str, str]:
    return dict(
        re.findall(
            r'^\s*([A-Za-z_][A-Za-z_0-9]*)\["([^"]*)"\]$',
            markdown,
            re.MULTILINE,
        )
    )


def _module_nodes(markdown: str) -> dict[str, str]:
    labels = _node_labels(markdown)
    return {
        module: node_id
        for module in MODULES
        for node_id, label in labels.items()
        if module in label
    }


def _module_edges(markdown: str) -> set[tuple[str, str]]:
    nodes = _node_labels(markdown)
    modules = {
        node_id: next(module for module in MODULES if module in label)
        for node_id, label in nodes.items()
        if any(module in label for module in MODULES)
    }
    edges = re.findall(
        r"^\s*([A-Za-z_][A-Za-z_0-9]*)\s+-->(?:\|[^|]*\|)?\s*"
        r"([A-Za-z_][A-Za-z_0-9]*)$",
        markdown,
        re.MULTILINE,
    )
    return {(modules[source], modules[target]) for source, target in edges}


def test_focused_map_reuses_index_and_keeps_static_edges_and_stable_ids(
    indexed_project: tuple[Path, Path],
) -> None:
    project, atlas = indexed_project
    shutil.rmtree(project)

    first = _diagram(analyze(atlas, "app.entry", direction="dependencies", depth=2))
    second = _diagram(analyze(atlas, "app.entry", direction="dependencies", depth=2))

    assert first == second
    assert "```mermaid\nflowchart LR\n" in first
    assert "app/entry.py" in first
    assert "app/shared.py" in first
    assert _module_nodes(first).keys() == {
        "app.entry",
        "app.left.common",
        "app.right.common",
        "app.cycle_a",
        "app.cycle_b",
        "app.shared",
    }
    assert _module_edges(first) == {
        ("app.entry", "app.left.common"),
        ("app.entry", "app.right.common"),
        ("app.entry", "app.cycle_a"),
        ("app.left.common", "app.shared"),
        ("app.right.common", "app.shared"),
        ("app.cycle_a", "app.cycle_b"),
        ("app.cycle_b", "app.cycle_a"),
        ("app.cycle_b", "app.shared"),
    }


def test_focused_map_resolves_exact_paths_for_same_basename_modules(
    indexed_project: tuple[Path, Path],
) -> None:
    _, atlas = indexed_project

    left = _diagram(analyze(atlas, "app/left/common.py", depth=1))
    right = _diagram(analyze(atlas, "app/right/common.py", depth=1))

    assert set(_module_nodes(left)) == {"app.left.common", "app.shared"}
    assert set(_module_nodes(right)) == {"app.right.common", "app.shared"}
    assert _module_edges(left) == {("app.left.common", "app.shared")}
    assert _module_edges(right) == {("app.right.common", "app.shared")}
    with pytest.raises(ValueError):
        analyze(atlas, "common")


def test_focused_map_node_ids_are_stable_across_depths_and_directions(
    indexed_project: tuple[Path, Path],
) -> None:
    _, atlas = indexed_project
    selections = [
        ("app.entry", "dependencies", 0),
        ("app.entry", "dependencies", 1),
        ("app.entry", "dependencies", 2),
        ("app.shared", "dependents", 1),
        ("app.shared", "dependents", 2),
        ("app.left.common", "dependencies", 1),
    ]
    stable_ids: dict[str, str] = {}

    for module, direction, depth in selections:
        markdown = _diagram(analyze(atlas, module, direction=direction, depth=depth))
        nodes = _module_nodes(markdown)
        assert len(set(nodes.values())) == len(nodes)
        for module_id, node_id in nodes.items():
            if module_id in stable_ids:
                assert node_id == stable_ids[module_id]
            stable_ids[module_id] = node_id


@pytest.mark.parametrize(
    ("depth", "expected", "absent"),
    [
        (0, {"app.entry"}, MODULES - {"app.entry"}),
        (
            1,
            {"app.entry", "app.left.common", "app.right.common", "app.cycle_a"},
            {"app.cycle_b", "app.shared"},
        ),
        (
            2,
            {
                "app.entry",
                "app.left.common",
                "app.right.common",
                "app.cycle_a",
                "app.cycle_b",
                "app.shared",
            },
            {"app.consumer", "app.isolated"},
        ),
    ],
)
def test_focused_map_depth_limits_dependency_expansion(
    indexed_project: tuple[Path, Path],
    depth: int,
    expected: set[str],
    absent: set[str],
) -> None:
    _, atlas = indexed_project
    markdown = _diagram(analyze(atlas, "app.entry", depth=depth))
    modules = set(_module_nodes(markdown))

    assert modules == expected
    assert not (modules & absent)


def test_focused_map_dependents_preserve_original_edge_direction(
    indexed_project: tuple[Path, Path],
) -> None:
    _, atlas = indexed_project
    markdown = _diagram(analyze(atlas, "app.shared", direction="dependents", depth=2))

    assert set(_module_nodes(markdown)) == {
        "app.shared",
        "app.left.common",
        "app.right.common",
        "app.cycle_b",
        "app.consumer",
        "app.entry",
        "app.cycle_a",
    }
    assert ("app.left.common", "app.shared") in _module_edges(markdown)
    assert ("app.shared", "app.left.common") not in _module_edges(markdown)
    assert ("app.entry", "app.left.common") in _module_edges(markdown)


def test_focused_map_handles_cycles_isolated_modules_and_invalid_inputs(
    indexed_project: tuple[Path, Path],
) -> None:
    _, atlas = indexed_project
    cycle = _diagram(analyze(atlas, "app.cycle_a", depth=2))
    isolated = _diagram(analyze(atlas, "app.isolated", depth=2))

    assert {"app.cycle_a", "app.cycle_b", "app.shared"} <= set(_module_nodes(cycle))
    assert ("app.cycle_a", "app.cycle_b") in _module_edges(cycle)
    assert ("app.cycle_b", "app.cycle_a") in _module_edges(cycle)
    assert set(_module_nodes(isolated)) == {"app.isolated"}
    assert "-->" not in isolated

    with pytest.raises(ValueError):
        analyze(atlas, "app.missing")
    with pytest.raises(ValueError):
        analyze(atlas, "app.entry", depth=-1)


def test_focused_map_cli_is_registered_and_exports_markdown(
    indexed_project: tuple[Path, Path],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project, atlas = indexed_project
    shutil.rmtree(project)
    output = tmp_path / "reports" / "focused.md"

    assert (
        main(
            [
                "focused-map",
                "--atlas",
                str(atlas),
                "--module",
                "app.entry",
                "--depth",
                "1",
                "--out",
                str(output),
            ]
        )
        == 0
    )

    assert output.is_file()
    assert "app.entry" in output.read_text(encoding="utf-8")
    assert "已生成聚焦模块静态依赖图" in capsys.readouterr().out


def test_focused_map_cli_prints_dependents_from_existing_index(
    indexed_project: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    project, atlas = indexed_project
    shutil.rmtree(project)

    assert (
        main(
            [
                "focused-map",
                "--atlas",
                str(atlas / "index.json"),
                "--module",
                "app/shared.py",
                "--direction",
                "dependents",
                "--depth",
                "1",
            ]
        )
        == 0
    )

    captured = capsys.readouterr()
    assert not captured.err
    assert "```mermaid" in captured.out
    assert set(_module_nodes(captured.out)) == {
        "app.shared",
        "app.left.common",
        "app.right.common",
        "app.cycle_b",
        "app.consumer",
    }
    assert ("app.left.common", "app.shared") in _module_edges(captured.out)


def test_focused_map_cli_rejects_invalid_depth(
    indexed_project: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    _, atlas = indexed_project

    with pytest.raises(SystemExit) as exit_info:
        main(
            [
                "focused-map",
                "--atlas",
                str(atlas),
                "--module",
                "app.entry",
                "--depth",
                "-1",
            ]
        )

    assert exit_info.value.code == 2
    assert "层数" in capsys.readouterr().err
