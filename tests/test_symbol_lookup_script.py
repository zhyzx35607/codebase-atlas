from __future__ import annotations

import os
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest


def test_symbol_lookup_smoke_script_runs_from_source_checkout(tmp_path: Path) -> None:
    repository = Path(__file__).parents[1]
    temporary_root = tmp_path / "temporary"
    temporary_root.mkdir()
    environment = os.environ.copy()
    environment["TMPDIR"] = str(temporary_root)
    environment.pop("PYTHONPATH", None)
    result = subprocess.run(
        [sys.executable, str(repository / "scripts" / "smoke_symbol_lookup.py")],
        cwd=tmp_path,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert "符号查询冒烟通过" in result.stdout
    assert "真实 CLI scan" in result.stdout
    assert "两个同名定义" in result.stdout
    assert not result.stderr
    assert not list(temporary_root.iterdir())


def test_symbol_lookup_smoke_uses_real_cli_and_cleans_project(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository = Path(__file__).resolve().parents[1]
    temporary_root = tmp_path / "temporary"
    temporary_root.mkdir()
    monkeypatch.setenv("TMPDIR", str(temporary_root))
    monkeypatch.setattr(tempfile, "tempdir", None)
    original_run = subprocess.run
    cli_commands: list[list[str]] = []
    projects: set[Path] = set()

    def run_with_project_check(
        command: list[str], **arguments: Any
    ) -> subprocess.CompletedProcess[str]:
        if command[:3] == [sys.executable, "-m", "atlas"]:
            project = Path(arguments["cwd"]).resolve()
            assert project.is_relative_to(temporary_root)
            assert (project / "sample_app" / "consumer.py").is_file()
            cli_commands.append(command[3:])
            projects.add(project)
        return original_run(command, **arguments)

    monkeypatch.setattr(subprocess, "run", run_with_project_check)
    script = runpy.run_path(str(repository / "scripts" / "smoke_symbol_lookup.py"))

    assert script["main"]() == 0
    assert [command[0] for command in cli_commands] == [
        "scan",
        "symbol-query",
        "symbol-query",
    ]
    lookup = cli_commands[1]
    assert lookup[1] == "lookup"
    assert lookup[lookup.index("--kind") + 1] == "function"
    assert "--exact" in lookup
    assert "--calls" in lookup
    assert lookup[lookup.index("--format") + 1] == "json"
    no_match = cli_commands[2]
    assert no_match[1] == "missing_lookup"
    assert "--exact" in no_match
    assert len(projects) == 1
    assert not any(project.exists() for project in projects)
    assert not list(temporary_root.iterdir())
