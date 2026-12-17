from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _run(project: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "atlas", "repository-tour", str(project), *arguments],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=False,
    )


def test_repository_tour_cli_renders_real_markdown_and_json(tmp_path: Path) -> None:
    project = tmp_path / "sample_service"
    project.mkdir()
    (project / "main.py").write_text(
        "from service import load_item\n\ndef main():\n    return load_item()\n",
        encoding="utf-8",
    )
    (project / "service.py").write_text(
        "def load_item():\n    return {'id': 1}\n", encoding="utf-8"
    )

    markdown = _run(project, "--format", "markdown")

    assert markdown.returncode == 0, markdown.stderr
    assert "# sample_service 仓库导览" in markdown.stdout
    assert "main.py" in markdown.stdout
    assert "service.py" in markdown.stdout
    assert "常见应用入口" in markdown.stdout

    output = tmp_path / "reports" / "repository-tour.json"
    json_result = _run(project, "--format", "json", "--output", str(output))

    assert json_result.returncode == 0, json_result.stderr
    assert "已生成仓库导览：" in json_result.stdout
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["schema"] == "codebase-atlas.repository-tour.v1"
    assert {module["path"] for module in report["modules"]} == {
        "main.py",
        "service.py",
    }
    assert report["entrypoints"][0]["path"] == "main.py"


def test_repository_tour_cli_reports_empty_project_and_missing_entrypoint(
    tmp_path: Path,
) -> None:
    project = tmp_path / "empty_project"
    project.mkdir()

    result = _run(project, "--format", "markdown")

    assert result.returncode == 0, result.stderr
    assert "暂无可展示的模块。" in result.stdout
    assert "未识别到常见项目入口点。" in result.stdout
    assert "未发现可索引的源码模块。" in result.stdout
