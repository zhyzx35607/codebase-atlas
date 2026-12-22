from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _write(root: Path, relative_path: str, contents: str) -> None:
    path = root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents, encoding="utf-8")


def _create_project(root: Path) -> None:
    for package in ("pkg", "consumer", "peer"):
        _write(root, f"{package}/__init__.py", "")

    _write(
        root,
        "pkg/target.py",
        "from pkg.provider import provide\n\nfrom pkg.utility import Utility\n",
    )
    _write(root, "pkg/provider.py", "def provide():\n    return None\n")
    _write(root, "pkg/utility.py", "class Utility:\n    pass\n")
    _write(
        root,
        "consumer/first.py",
        "# Imports are deliberately on distinct lines.\n"
        "import pkg.target\n"
        "VALUE = 1\n"
        "from pkg import target\n",
    )
    _write(root, "consumer/second.py", "\nfrom pkg.target import Entry\n")

    _write(root, "peer/target.py", "VALUE = 2\n")
    _write(root, "target.py", "VALUE = 3\n")


def _run(project: Path, file_path: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "atlas", "file-deps", str(project), file_path],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=False,
    )


def test_file_deps_reports_direct_dependencies_and_dependents_with_source_lines(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)

    result = _run(project, "pkg/target.py")

    assert result.returncode == 0, result.stderr
    assert "文件：pkg/target.py（语言：python）" in result.stdout
    assert "直接依赖（2）：" in result.stdout
    assert "pkg.provider（pkg/provider.py；语言：python；行号：1）" in result.stdout
    assert "pkg.utility（pkg/utility.py；语言：python；行号：3）" in result.stdout
    assert "被依赖（2）：" in result.stdout
    assert "consumer.first（consumer/first.py；语言：python；行号：2、4）" in (
        result.stdout
    )
    assert "consumer.second（consumer/second.py；语言：python；行号：2）" in (
        result.stdout
    )
    assert "peer.target（peer/target.py；" not in result.stdout
    assert "  target（target.py；" not in result.stdout


def test_file_deps_reports_unknown_project_relative_path(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)

    result = _run(project, "missing/target.py")

    assert result.returncode != 0
    assert "missing/target.py" in result.stderr


def test_file_deps_reports_zero_relations_for_same_basename_file(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)

    result = _run(project, "peer/target.py")

    assert result.returncode == 0, result.stderr
    assert "文件：peer/target.py（语言：python）" in result.stdout
    assert "直接依赖（0）：" in result.stdout
    assert "被依赖（0）：" in result.stdout
    assert "（无已解析的项目内关系）" in result.stdout
    assert "pkg.target（pkg/target.py；" not in result.stdout
    assert "  target（target.py；" not in result.stdout


def test_file_deps_omits_relationships_with_ambiguous_module_ids(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _write(project, "consumer.py", "from shared import value\n")
    _write(project, "shared.py", "value = 1\n")
    _write(project, "src/shared.py", "value = 2\n")

    result = _run(project, "consumer.py")

    assert result.returncode == 0, result.stderr
    assert "直接依赖（0）：" in result.stdout
    assert "模块标识重复导致部分关系有歧义，已省略以避免误报。" in result.stdout
    assert "shared.py；语言：python" not in result.stdout
    assert "src/shared.py；语言：python" not in result.stdout


def test_file_deps_rejects_file_with_ambiguous_module_id(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _write(project, "shared.py", "value = 1\n")
    _write(project, "src/shared.py", "value = 2\n")

    result = _run(project, "shared.py")

    assert result.returncode != 0
    assert "文件对应的模块标识存在歧义：shared.py" in result.stderr
