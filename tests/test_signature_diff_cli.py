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


def test_signature_diff_reports_function_and_method_changes_without_mutating_repo(
    tmp_path: Path,
) -> None:
    workspace = Path(__file__).parents[1]
    repository = tmp_path / "signature-api"
    package = repository / "src" / "sample_api"
    package.mkdir(parents=True)
    _git(repository, "init", "--quiet")
    _git(repository, "config", "user.name", "Atlas Fixture")
    _git(repository, "config", "user.email", "fixture@localhost")

    source = package / "api.py"
    source.write_text(
        "__all__ = ['kept', 'removed', 'annotated', 'Worker']\n"
        "\n"
        "def kept(value: int) -> int:\n"
        "    return value\n"
        "\n"
        "def removed(value: int) -> str:\n"
        "    return str(value)\n"
        "\n"
        "def annotated(value: int) -> int:\n"
        "    return value\n"
        "\n"
        "class Worker:\n"
        "    def run(self, value: int) -> int:\n"
        "        return value\n",
        encoding="utf-8",
    )
    other_source = package / "other.py"
    other_source.write_text(
        "def side(value: int) -> int:\n"
        "    return value\n",
        encoding="utf-8",
    )
    _git(repository, "add", "src")
    _git(repository, "commit", "--quiet", "-m", "建立签名基准")

    source.write_text(
        "__all__ = ['kept', 'annotated', 'added', 'Worker']\n"
        "\n"
        "def kept(value: int, *, strict: bool = False) -> int:\n"
        "    return value\n"
        "\n"
        "def annotated(value: str) -> str:\n"
        "    return value\n"
        "\n"
        "def added(label: str) -> str:\n"
        "    return label\n"
        "\n"
        "class Worker:\n"
        "    def run(self, value: int, *, timeout: float = 1.0) -> int:\n"
        "        return value\n",
        encoding="utf-8",
    )
    other_source.write_text(
        "def side(value: str) -> str:\n"
        "    return value\n",
        encoding="utf-8",
    )
    _git(repository, "add", "src")
    _git(repository, "commit", "--quiet", "-m", "更新函数和方法签名")

    source.write_text(
        source.read_text(encoding="utf-8")
        + "\ndef uncommitted(value: str) -> str:\n    return value\n",
        encoding="utf-8",
    )
    before = (
        _git(repository, "rev-parse", "HEAD"),
        _git(repository, "write-tree"),
        _git(repository, "status", "--porcelain=v1"),
        _git(repository, "diff", "--binary", "HEAD"),
    )

    directory_report = _signature_diff(
        workspace,
        repository,
        "--path",
        "src/sample_api",
    )
    directory_changes = directory_report["changes"]
    assert isinstance(directory_changes, list)
    assert {change["name"] for change in directory_changes} == {
        "kept",
        "removed",
        "annotated",
        "added",
        "Worker.run",
        "side",
    }
    assert all(change["name"] != "uncommitted" for change in directory_changes)

    file_report = _signature_diff(
        workspace,
        repository,
        "--path",
        "src/sample_api/api.py",
    )
    file_changes = file_report["changes"]
    assert isinstance(file_changes, list)
    assert {change["name"] for change in file_changes} == {
        "kept",
        "removed",
        "annotated",
        "added",
        "Worker.run",
    }

    by_name = {change["name"]: change for change in file_changes}
    assert by_name["added"]["change"] == "新增"
    assert by_name["added"]["base_location"] is None
    added_location = by_name["added"]["head_location"]
    assert added_location["path"] == "src/sample_api/api.py"
    assert added_location["line"] == 9
    assert added_location["signature"] == "def added(label: str) -> str"
    assert added_location["commit"] == _git(repository, "rev-parse", "HEAD")
    assert added_location["source_uri"].endswith("/api.py#L9")
    assert by_name["removed"]["change"] == "删除"
    removed_location = by_name["removed"]["base_location"]
    assert removed_location["path"] == "src/sample_api/api.py"
    assert removed_location["line"] == 6
    assert removed_location["signature"] == "def removed(value: int) -> str"
    assert removed_location["commit"] == _git(repository, "rev-parse", "HEAD~1")
    assert removed_location["source_uri"].endswith("/api.py#L6")
    assert by_name["removed"]["head_location"] is None
    assert by_name["Worker.run"]["change"] == "签名变化"
    assert by_name["Worker.run"]["base_location"]["line"] == 13
    assert by_name["Worker.run"]["head_location"]["line"] == 13
    assert by_name["annotated"]["change"] == "签名变化"
    assert by_name["annotated"]["base_signature"] == "def annotated(value: int) -> int"
    assert by_name["annotated"]["head_signature"] == "def annotated(value: str) -> str"
    assert "compatib" not in " ".join(by_name["annotated"].keys()).lower()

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
            "--path",
            "src/sample_api/api.py",
            "--format",
            "terminal",
        ],
        cwd=workspace,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "[新增]" in terminal_report
    assert "[删除]" in terminal_report
    assert "[签名变化] 函数：sample_api.api.Worker.run" in terminal_report
    assert "不判断运行时兼容性" in terminal_report
    assert "sample_api.api.kept" in terminal_report

    markdown_report = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "signature-diff",
            "HEAD~1",
            "HEAD",
            "--repo",
            str(repository),
            "--path",
            "src/sample_api/api.py",
            "--format",
            "markdown",
        ],
        cwd=workspace,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "| 新增 |" in markdown_report
    assert "| 删除 |" in markdown_report
    assert "基准：[src/sample_api/api.py:13]" in markdown_report
    assert "目标：[src/sample_api/api.py:13]" in markdown_report
    assert "不判断运行时兼容性" in markdown_report
    assert "def annotated(value: int) -> int" in markdown_report
    assert "def annotated(value: str) -> str" in markdown_report

    after = (
        _git(repository, "rev-parse", "HEAD"),
        _git(repository, "write-tree"),
        _git(repository, "status", "--porcelain=v1"),
        _git(repository, "diff", "--binary", "HEAD"),
    )
    assert after == before
