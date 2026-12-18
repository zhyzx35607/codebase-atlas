from __future__ import annotations

import os
import runpy
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest


def test_recovery_smoke_uses_installed_cli_and_cleans_temporary_project(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repository = Path(__file__).parents[1]
    temporary_root = tmp_path / "temporary"
    temporary_root.mkdir()
    monkeypatch.setenv("TMPDIR", str(temporary_root))
    monkeypatch.setenv("PYTHONPATH", str(repository))
    monkeypatch.chdir(tmp_path)
    original_run = subprocess.run
    commands: list[list[str]] = []
    projects: set[Path] = set()

    def check_installed_cli(
        command: list[str], **arguments: Any
    ) -> subprocess.CompletedProcess[str]:
        assert command[0] == str(Path(sys.executable).with_name("atlas"))
        assert "PYTHONPATH" not in arguments["env"]
        project = Path(arguments["cwd"])
        assert project.is_relative_to(temporary_root)
        assert (project / "catalog.py").is_file()
        assert (project / "checkout.py").is_file()
        commands.append(command[1:])
        projects.add(project)
        return original_run(command, **arguments)

    monkeypatch.setattr(subprocess, "run", check_installed_cli)
    script = runpy.run_path(
        str(repository / "scripts" / "smoke_atlas_ruff_recovery.py")
    )

    assert script["main"]() == 0
    assert [command[0] for command in commands] == [
        "scan",
        "symbol-query",
        "incremental-index",
        "symbol-query",
    ]
    for query in (commands[1], commands[3]):
        assert query[1] == "find_product"
        assert "--exact" in query and "--calls" in query
        assert query[query.index("--format") + 1] == "json"
    output = capsys.readouterr()
    assert "初次核对：定义 catalog.py:1；调用 checkout.py:4" in output.out
    assert "恢复后核对：定义 catalog.py:3；调用 checkout.py:7" in output.out
    assert "lookup(product_id)" in output.out
    assert "恢复冒烟通过" in output.out
    assert "$ atlas scan " in output.out
    assert str(Path(sys.executable).with_name("atlas")) not in output.out
    assert "<临时目录>" in output.out
    assert str(temporary_root) not in output.out
    assert not output.err
    assert len(projects) == 1
    assert not any(project.exists() for project in projects)
    assert not list(temporary_root.iterdir())


def test_recovery_smoke_rejects_stale_positions_after_source_moves(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repository = Path(__file__).parents[1]
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    original_run = subprocess.run
    original_report: str | None = None

    def substitute_stale_query(
        command: list[str], **arguments: Any
    ) -> subprocess.CompletedProcess[str]:
        nonlocal original_report
        result = original_run(command, **arguments)
        if command[1] == "symbol-query" and result.returncode == 0:
            if original_report is None:
                original_report = result.stdout
            else:
                return subprocess.CompletedProcess(
                    command, result.returncode, original_report, result.stderr
                )
        return result

    monkeypatch.setattr(subprocess, "run", substitute_stale_query)
    script = runpy.run_path(
        str(repository / "scripts" / "smoke_atlas_ruff_recovery.py")
    )

    assert script["main"]() == 1
    output = capsys.readouterr()
    assert "定义行与真实源码不一致" in output.err
    assert "恢复冒烟通过" not in output.out
    assert str(tmp_path) not in output.out + output.err
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("python_arguments", "python_optimize"),
    [(["-O"], None), ([], "1")],
    ids=["interpreter-flag", "environment-variable"],
)
def test_recovery_smoke_rejects_stale_positions_with_optimization(
    python_arguments: list[str],
    python_optimize: str | None,
    tmp_path: Path,
) -> None:
    repository = Path(__file__).parents[1]
    temporary_root = tmp_path / "temporary"
    temporary_root.mkdir()
    environment = os.environ.copy()
    environment.pop("PYTHONOPTIMIZE", None)
    if python_optimize is not None:
        environment["PYTHONOPTIMIZE"] = python_optimize
    environment["TMPDIR"] = str(temporary_root)
    bootstrap = """
import runpy
import subprocess
import sys

if sys.flags.optimize < 1:
    raise RuntimeError("Python optimization is not enabled")

original_run = subprocess.run
original_report = None

def substitute_stale_query(command, **arguments):
    global original_report
    result = original_run(command, **arguments)
    if command[1] == "symbol-query" and result.returncode == 0:
        if original_report is None:
            original_report = result.stdout
        else:
            return subprocess.CompletedProcess(
                command, result.returncode, original_report, result.stderr
            )
    return result

subprocess.run = substitute_stale_query
runpy.run_path(sys.argv[1], run_name="__main__")
"""
    result = subprocess.run(
        [
            sys.executable,
            *python_arguments,
            "-c",
            bootstrap,
            str(repository / "scripts" / "smoke_atlas_ruff_recovery.py"),
        ],
        cwd=tmp_path,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert result.returncode == 1
    assert "初次核对：定义 catalog.py:1；调用 checkout.py:4" in result.stdout
    assert "恢复冒烟失败：定义行与真实源码不一致" in result.stderr
    assert "恢复冒烟通过" not in result.stdout
    assert "<临时目录>" in result.stdout
    assert str(temporary_root) not in result.stdout + result.stderr
    assert not list(temporary_root.iterdir())
