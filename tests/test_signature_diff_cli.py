from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _signature_diff(
    workspace: Path,
    repository: Path,
    *arguments: str,
) -> dict[str, object]:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "signature-diff",
            "HEAD~1",
            "HEAD",
            "--repo",
            str(repository),
            "--format",
            "json",
            *arguments,
        ],
        cwd=workspace,
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def test_signature_diff_filters_paths_and_ignores_body_only_changes(
    tmp_path: Path,
) -> None:
    workspace = Path(__file__).parents[1]
    repository = tmp_path / "signature-api"
    package = repository / "src" / "sample_api"
    package.mkdir(parents=True)
    _git(repository, "init", "--quiet")
    _git(repository, "config", "user.name", "Atlas Fixture")
    _git(repository, "config", "user.email", "fixture@localhost")

    alpha = package / "alpha.py"
    alpha.write_text(
        "def alpha(value: int) -> int:\n"
        "    return value\n"
        "\n"
        "def body_only(value: int) -> int:\n"
        "    return value\n",
        encoding="utf-8",
    )
    beta = package / "beta.py"
    beta.write_text(
        "def beta(value: int) -> int:\n"
        "    return value\n",
        encoding="utf-8",
    )
    _git(repository, "add", "src")
    _git(repository, "commit", "--quiet", "-m", "建立签名基准")

    alpha.write_text(
        "def alpha(value: str) -> str:\n"
        "    return value\n"
        "\n"
        "def body_only(value: int) -> int:\n"
        "    return str(value)\n",
        encoding="utf-8",
    )
    beta.write_text(
        "def beta(value: int, *, strict: bool = False) -> int:\n"
        "    return value\n",
        encoding="utf-8",
    )
    _git(repository, "add", "src")
    _git(repository, "commit", "--quiet", "-m", "更新签名和函数体")

    selected = _signature_diff(
        workspace,
        repository,
        "--path",
        "src/sample_api/alpha.py",
    )
    selected_changes = selected["changes"]
    assert isinstance(selected_changes, list)
    assert [(change["name"], change["path"]) for change in selected_changes] == [
        ("alpha", "src/sample_api/alpha.py")
    ]

    all_changes = _signature_diff(workspace, repository)["changes"]
    assert isinstance(all_changes, list)
    assert {change["name"] for change in all_changes} == {"alpha", "beta"}
    assert all(change["name"] != "body_only" for change in all_changes)

    terminal_report = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "signature-diff",
            "HEAD~1",
            "HEAD",
            "--repo",
            str(repository),
        ],
        cwd=workspace,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "Python 函数与方法签名差异报告" in terminal_report
    assert "不判断运行时兼容性" in terminal_report
    assert "sample_api.alpha.alpha" not in terminal_report
    assert "src/sample_api/alpha.py:" in terminal_report
