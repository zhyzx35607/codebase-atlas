from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[1]


def _run(project: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(REPOSITORY), environment.get("PYTHONPATH", "")) if part
    )
    return subprocess.run(
        [sys.executable, "-m", "atlas", *arguments],
        cwd=project,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def _create_project(project: Path) -> None:
    (project / "app").mkdir(parents=True)
    (project / "app.py").write_text("def main():\n    return 1\n", encoding="utf-8")
    (project / "app" / "store.py").write_text(
        "def load():\n    return None\n", encoding="utf-8"
    )

    rust = project / "native"
    (rust / "src").mkdir(parents=True)
    (rust / "Cargo.toml").write_text(
        '[package]\nname = "native"\nversion = "0.1.0"\n', encoding="utf-8"
    )
    (rust / "src" / "lib.rs").write_text(
        "mod helpers;\npub fn total() -> i32 { helpers::value() }\n",
        encoding="utf-8",
    )
    (rust / "src" / "helpers.rs").write_text(
        "pub fn value() -> i32 { 1 }\n", encoding="utf-8"
    )


def test_module_overview_reads_scan_index_and_exports_markdown(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)

    indexed = _run(project, "scan", ".", "--out", ".atlas")
    assert indexed.returncode == 0, indexed.stderr

    default_index = _run(project, "module-overview")
    assert default_index.returncode == 0, default_index.stderr
    for expected in (
        "文件：4 个",
        "模块：2 个",
        "Python：2 个文件",
        "Rust：2 个文件",
        "app：2 个文件",
        "native：2 个文件",
    ):
        assert expected in default_index.stdout

    moved_project = tmp_path / "moved-project"
    project.rename(moved_project)
    project = moved_project
    (project / "added.py").write_text("def added():\n    return 2\n", encoding="utf-8")
    (project / "app.py").write_text("def changed():\n    return 3\n", encoding="utf-8")

    reused_index = _run(project, "module-overview")
    assert reused_index.returncode == 0, reused_index.stderr
    assert reused_index.stdout == default_index.stdout

    (project / ".atlas").rename(project / "saved-index")
    directory_index = _run(project, "module-overview", "--atlas", "saved-index")
    assert directory_index.returncode == 0, directory_index.stderr
    assert directory_index.stdout == default_index.stdout

    output = tmp_path / "reports" / "module-overview.md"
    exported = _run(
        project,
        "module-overview",
        "--atlas",
        "saved-index/index.json",
        "--output",
        str(output),
    )
    assert exported.returncode == 0, exported.stderr
    markdown = output.read_text(encoding="utf-8")
    assert markdown.startswith("# 模块概览\n")
    for expected in (
        "app",
        "native",
        "Python",
        "Rust",
        "- 文件：4 个",
        "- 模块：2 个",
    ):
        assert expected in markdown
    assert "| app | 2 |" in markdown
    assert "| native | 2 |" in markdown


@pytest.mark.parametrize("arguments", [(), ("--atlas", "missing-atlas")])
def test_module_overview_missing_index_suggests_scan_and_atlas_option(
    tmp_path: Path, arguments: tuple[str, ...]
) -> None:
    project = tmp_path / "project"
    project.mkdir()

    result = _run(project, "module-overview", *arguments)

    assert result.returncode != 0
    message = result.stdout + result.stderr
    assert "索引文件不存在" in message
    assert "atlas scan" in message
    assert "--atlas" in message
