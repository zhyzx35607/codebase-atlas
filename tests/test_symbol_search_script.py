from __future__ import annotations

import os
import runpy
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest


def test_symbol_search_smoke_script_runs_from_source_checkout(tmp_path: Path) -> None:
    repository = Path(__file__).parents[1]
    temporary_root = tmp_path / "temporary"
    temporary_root.mkdir()
    environment = os.environ.copy()
    environment["TMPDIR"] = str(temporary_root)
    environment.pop("PYTHONPATH", None)
    result = subprocess.run(
        [sys.executable, str(repository / "scripts" / "smoke_symbol_search.py")],
        cwd=tmp_path,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert "符号搜索冒烟通过" in result.stdout
    assert "临时 Git 仓库已初始化" in result.stdout
    assert "函数 build_catalog catalog.py:5" in result.stdout
    assert "类 Catalog catalog.py:1" in result.stdout
    assert "checkout.py:4" in result.stdout
    assert "Python/Rust 语言筛选及 py/rs 别名" in result.stdout
    assert "--path、--context 和 --limit" in result.stdout
    assert "HTML 阅读页" in result.stdout
    assert not result.stderr
    assert not list(temporary_root.iterdir())


def test_symbol_search_smoke_uses_real_git_repository(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = Path(__file__).resolve().parents[1]
    original_run = subprocess.run
    cli_commands: list[list[str]] = []
    projects: set[Path] = set()

    def run_with_git_check(
        command: list[str], **arguments: Any
    ) -> subprocess.CompletedProcess[str]:
        if command[:3] == [sys.executable, "-m", "atlas"]:
            project = Path(arguments["cwd"]).resolve()
            assert project != repository
            git_root = original_run(
                ["git", "rev-parse", "--show-toplevel"],
                cwd=project,
                env=arguments["env"],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            )
            assert Path(git_root.stdout.strip()).resolve() == project
            if project not in projects:
                commit = original_run(
                    ["git", "log", "-1", "--format=%an <%ae>"],
                    cwd=project,
                    env=arguments["env"],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                assert (
                    commit.stdout.strip() == "Atlas Smoke <atlas-smoke@example.invalid>"
                )
                fixture = original_run(
                    ["git", "show", "HEAD:text_samples/notes.py"],
                    cwd=project,
                    env=arguments["env"],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                assert "ATLAS_SEARCH_NEEDLE python first" in fixture.stdout
            cli_commands.append(command[3:])
            projects.add(project)
        return original_run(command, **arguments)

    monkeypatch.setattr(subprocess, "run", run_with_git_check)
    script = runpy.run_path(str(repository / "scripts" / "smoke_symbol_search.py"))

    assert script["main"]() == 0
    command_names = [command[0] for command in cli_commands]
    assert command_names[0] == "scan"
    assert command_names.count("scan") == 1
    assert command_names.count("symbol-query") == 2
    searches = [command for command in cli_commands if command[0] == "search"]
    languages = {
        command[command.index("--language") + 1]
        for command in searches
        if "--language" in command
    }
    assert languages == {"python", "py", "rust", "rs"}
    assert any("--mode" in command and "text" in command for command in searches)
    assert any("--format" in command and "html" in command for command in searches)
    assert any(
        all(option in command for option in ("--path", "--context", "--limit"))
        for command in searches
    )
    assert len(projects) == 1
    assert not any(project.exists() for project in projects)
