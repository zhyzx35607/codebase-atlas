from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _git(root: Path, *arguments: str, date: str | None = None) -> str:
    environment = os.environ.copy()
    if date is not None:
        environment["GIT_AUTHOR_DATE"] = date
        environment["GIT_COMMITTER_DATE"] = date
    result = subprocess.run(
        ["git", "-C", str(root), *arguments],
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    )
    return result.stdout.strip()


def _create_repository(root: Path) -> None:
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    _git(root, "config", "user.name", "Atlas Fixture")
    _git(root, "config", "user.email", "fixture@example.test")
    source = root / "app.py"
    source.write_text("def calculate(value):\n    return value + 1\n", encoding="utf-8")
    _git(root, "add", "app.py")
    _git(root, "commit", "-m", "add calculator", date="2024-01-05T09:00:00+00:00")

    source.write_text("def calculate(value):\n    return value + 2\n", encoding="utf-8")
    _git(root, "add", "app.py")
    _git(root, "commit", "-m", "adjust calculator", date="2024-01-12T09:00:00+00:00")


def _run(project: Path, *options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "module-risk-heatmap",
            str(project),
            *options,
        ],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=False,
    )


def test_module_risk_heatmap_cli_writes_markdown_and_creates_parent(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    _create_repository(project)
    output = tmp_path / "reports" / "risk" / "heatmap.md"

    result = _run(
        project,
        "--since",
        "2024-01-01",
        "--until",
        "2024-01-31",
        "--format",
        "markdown",
        "--out",
        str(output),
    )

    assert result.returncode == 0, result.stderr
    assert output.is_file()
    assert output.read_text(encoding="utf-8").startswith("# ")
    assert result.stdout.startswith("已写入模块风险热图报告：")
    assert str(output) in result.stdout


def test_module_risk_heatmap_cli_prints_text_and_has_chinese_help(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    _create_repository(project)

    result = _run(
        project,
        "--since",
        "2024-01-05",
        "--until",
        "2024-01-12",
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip()

    help_result = subprocess.run(
        [sys.executable, "-m", "atlas", "module-risk-heatmap", "--help"],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=False,
    )
    assert help_result.returncode == 0
    assert "模块风险热图" in help_result.stdout
    assert "--since" in help_result.stdout
    assert "--until" in help_result.stdout
    assert "--format" in help_result.stdout
    assert "--out" in help_result.stdout
