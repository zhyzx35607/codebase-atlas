from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from atlas import architecture_report
from atlas import module_guide
from atlas.module_guide import analyze, render_json, render_markdown

REPOSITORY = Path(__file__).resolve().parents[1]


def _write(project: Path, relative_path: str, content: str) -> None:
    target = project / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def test_module_guide_cli_exports_project_hierarchy_and_entrypoint(
    tmp_path: Path,
) -> None:
    project = tmp_path / "sample-project"
    _write(
        project,
        "sample_app/__init__.py",
        '"""Sample application for managing inventory orders."""\n',
    )
    _write(
        project,
        "sample_app/api.py",
        '"""Public API for searching inventory items."""\n\n'
        "from sample_app.orders.service import find_order_item\n\n"
        "def find_item(item_id: int) -> dict:\n"
        "    return find_order_item(item_id)\n",
    )
    _write(
        project,
        "sample_app/orders/__init__.py",
        '"""Order workflows for the sample application."""\n',
    )
    _write(
        project,
        "sample_app/orders/service.py",
        '"""Coordinates order item lookup and fulfillment."""\n\n'
        "from sample_app.repository import load_item\n\n"
        "def find_order_item(item_id: int) -> dict:\n"
        "    return load_item(item_id)\n",
    )
    _write(
        project,
        "sample_app/repository.py",
        '"""Loads inventory records from storage."""\n\n'
        "def load_item(item_id: int) -> dict:\n"
        '    return {"id": item_id}\n',
    )
    _write(
        project,
        "main.py",
        "from sample_app.api import find_item\n\n"
        "def main() -> dict:\n"
        "    return find_item(1)\n",
    )
    output = tmp_path / "reports" / "module-guide.md"
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(REPOSITORY), environment.get("PYTHONPATH", "")) if part
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "module-guide",
            str(project),
            "--output",
            str(output),
        ],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert output.is_file()
    assert str(output) in result.stdout
    guide = output.read_text(encoding="utf-8")
    assert guide.lstrip().startswith("#")
    for expected in (
        "sample_app",
        "sample_app.orders",
        "Sample application for managing inventory orders",
        "sample_app/api.py",
        "sample_app/orders/service.py",
        "入口",
        "main.py:1",
    ):
        assert expected in guide


def test_module_guide_analyze_uses_directory_documentation_and_symbols(
    tmp_path: Path,
) -> None:
    project = tmp_path / "sample-project"
    _write(project, "README.md", "Sample project guide.\n\nMore details.\n")
    _write(
        project,
        "main.py",
        "from inventory.api import find_item\n\n"
        "def main() -> dict:\n"
        "    return find_item(1)\n",
    )
    _write(
        project,
        "inventory/README.md",
        "Inventory package documentation.\n",
    )
    _write(
        project,
        "inventory/__init__.py",
        '"""Fallback package documentation."""\n',
    )
    _write(
        project,
        "inventory/api.py",
        '"""Fallback API documentation."""\n\n'
        "def find_item(item_id: int) -> dict:\n"
        '    """Find one item."""\n'
        '    return {"id": item_id}\n',
    )
    _write(
        project,
        "inventory/storage/repository.py",
        '"""Provides inventory persistence operations."""\n\n'
        "def load_item(item_id: int) -> dict:\n"
        '    return {"id": item_id}\n',
    )

    report = analyze(project)
    directories = {directory["path"]: directory for directory in report["directories"]}

    assert set(directories) == {".", "inventory", "inventory/storage"}
    assert directories["."]["purpose"] == "Sample project guide."
    assert directories["inventory"]["purpose"] == "Inventory package documentation."
    assert (
        directories["inventory/storage"]["purpose"]
        == "Provides inventory persistence operations."
    )
    assert directories["."]["entry_locations"] == [
        {"path": "main.py", "line": 1, "reason": "常见应用入口"}
    ]
    assert any(file["path"] == "main.py" for file in directories["."]["primary_files"])
    assert any(
        "find_item" in file["symbols"]
        for file in directories["inventory"]["files"]
        if file["path"] == "inventory/api.py"
    )
    assert all(
        len(directory["primary_files"]) <= 3 for directory in directories.values()
    )
    assert "dependencies" not in report

    markdown = render_markdown(report)
    serialized = render_json(report)
    assert "Inventory package documentation." in markdown
    assert "main.py:1" in markdown
    assert json.loads(serialized) == report


def test_module_guide_analyze_handles_empty_projects(tmp_path: Path) -> None:
    project = tmp_path / "empty-project"
    project.mkdir()
    report = analyze(project)

    assert report["directories"] == []
    assert report["notices"] == ["未发现可索引的源码模块。", "未识别到常见项目入口点。"]
    assert "暂无可展示的目录或模块。" in render_markdown(report)
    assert json.loads(render_json(report)) == report


def test_module_guide_reuses_index_for_architecture_analysis(
    tmp_path: Path, monkeypatch
) -> None:
    project = tmp_path / "sample-project"
    _write(project, "main.py", "def main() -> None:\n    pass\n")
    original_index_project = module_guide.index_project
    indexed_projects = []

    def index_once(path: Path) -> dict:
        indexed_projects.append(path)
        return original_index_project(path)

    def reject_reindex(_path: Path) -> dict:
        raise AssertionError("architecture report should reuse the module guide index")

    monkeypatch.setattr(module_guide, "index_project", index_once)
    monkeypatch.setattr(architecture_report, "index_project", reject_reindex)

    analyze(project)

    assert indexed_projects == [project.resolve()]
