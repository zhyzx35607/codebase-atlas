from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from atlas.changed_files_test_map import analyze

_REPOSITORY = Path(__file__).resolve().parents[1]


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _sample_repository(path: Path) -> tuple[Path, str]:
    path.mkdir()
    _git(path, "init", "-q", "--template=")
    _git(path, "config", "user.name", "Atlas Fixture")
    _git(path, "config", "user.email", "fixture@example.invalid")
    _git(path, "config", "commit.gpgsign", "false")

    (path / "catalog.py").write_text(
        'def list_products():\n    return ["tea"]\n', encoding="utf-8"
    )
    tests = path / "tests"
    (tests / "unit").mkdir(parents=True)
    (tests / "unit" / "test_catalog.py").write_text(
        "def test_catalog_contract():\n    assert True\n", encoding="utf-8"
    )
    (tests / "test_checkout.py").write_text(
        "from catalog import list_products\n\n"
        "def test_checkout_products():\n"
        '    assert list_products() == ["tea"]\n',
        encoding="utf-8",
    )
    for name in ("notes", "unrelated"):
        (tests / f"test_{name}.py").write_text(
            f"def test_{name}():\n    assert True\n", encoding="utf-8"
        )
    (path / "orphan.py").write_text(
        "def untested_operation():\n    return 1\n", encoding="utf-8"
    )
    docs = path / "docs"
    docs.mkdir()
    (docs / "notes.txt").write_text("Initial note.\n", encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-qm", "添加源码和测试")
    return path, _git(path, "rev-parse", "HEAD")


def _run_cli(*arguments: str) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    source_root = str(_REPOSITORY / "src")
    environment["PYTHONPATH"] = os.pathsep.join(
        part
        for part in (
            source_root,
            str(_REPOSITORY),
            environment.get("PYTHONPATH", ""),
        )
        if part
    )
    return subprocess.run(
        [sys.executable, "-m", "codebase_atlas", "changed-files-test-map", *arguments],
        cwd=_REPOSITORY,
        check=False,
        capture_output=True,
        text=True,
        env=environment,
    )


def test_changed_files_map_matches_real_test_and_guides_unmatched_changes(
    tmp_path: Path,
) -> None:
    repository, _ = _sample_repository(tmp_path / "project")
    (repository / "catalog.py").write_text(
        'def list_products():\n    return list(("tea",))\n', encoding="utf-8"
    )
    (repository / "orphan.py").write_text(
        "def untested_operation():\n    return 2\n", encoding="utf-8"
    )
    (repository / "docs" / "notes.txt").write_text("Updated note.\n", encoding="utf-8")

    report = analyze(repository, working_tree=True)
    files = {entry["path"]: entry for entry in report["files"]}
    assert set(files) == {"catalog.py", "orphan.py", "docs/notes.txt"}
    matches = {test["path"]: test["reason"] for test in files["catalog.py"]["tests"]}
    assert set(matches) == {"tests/unit/test_catalog.py", "tests/test_checkout.py"}
    assert matches["tests/unit/test_catalog.py"] == "测试文件名与变更模块名匹配。"
    assert "导入" in matches["tests/test_checkout.py"]
    assert "test_checkout_products" in matches["tests/test_checkout.py"]
    assert "list_products" in matches["tests/test_checkout.py"]
    assert files["orphan.py"]["tests"] == []
    assert "未找到" in files["orphan.py"]["reason"]
    assert files["docs/notes.txt"]["tests"] == []
    assert "不支持" in files["docs/notes.txt"]["reason"]

    filtered = analyze(repository, working_tree=True, files=["catalog.py"])
    assert filtered["files"] == [files["catalog.py"]]

    markdown_path = tmp_path / "reports" / "working-tree.md"
    result = _run_cli(
        "--repo",
        str(repository),
        "--working-tree",
        "--markdown",
        str(markdown_path),
    )
    assert result.returncode == 0, result.stderr
    assert "变更文件测试地图" in result.stdout
    markdown = markdown_path.read_text(encoding="utf-8")
    for evidence in (
        "catalog.py",
        "tests/unit/test_catalog.py",
        "tests/test_checkout.py",
        "test_checkout_products",
        "orphan.py",
        "notes.txt",
    ):
        assert evidence in result.stdout
        assert evidence in markdown
    assert "tests/test_notes.py" not in result.stdout
    assert "tests/test_notes.py" not in markdown

    filtered_result = _run_cli(
        "--repo",
        str(repository),
        "--working-tree",
        "--file",
        "catalog.py",
    )
    assert filtered_result.returncode == 0, filtered_result.stderr
    assert "tests/unit/test_catalog.py" in filtered_result.stdout
    assert "tests/test_checkout.py" in filtered_result.stdout
    assert "orphan.py" not in filtered_result.stdout
    assert "docs/notes.txt" not in filtered_result.stdout


def test_changed_files_map_uses_historical_snapshots_for_api_and_cli(
    tmp_path: Path,
) -> None:
    repository, base = _sample_repository(tmp_path / "project")
    (repository / "catalog.py").write_text(
        'def list_products():\n    return list(("tea",))\n', encoding="utf-8"
    )
    _git(repository, "add", ".")
    _git(repository, "commit", "-qm", "更新源码")
    head = _git(repository, "rev-parse", "HEAD")
    (repository / "tests" / "unit" / "test_catalog.py").unlink()
    checkout_test = repository / "tests" / "test_checkout.py"
    checkout_test.write_text(
        "def test_future_checkout():\n    assert True\n", encoding="utf-8"
    )
    (repository / "tests" / "test_future.py").write_text(
        "from catalog import list_products\n\n"
        'def test_future_products():\n    assert list_products() == ["tea"]\n',
        encoding="utf-8",
    )
    _git(repository, "add", ".")
    _git(repository, "commit", "-qm", "后续版本替换测试")
    checkout_test.write_text(
        "from catalog import list_products\n\n"
        'def test_dirty_checkout():\n    assert list_products() == ["tea"]\n',
        encoding="utf-8",
    )

    report = analyze(repository, base=base, head=head)
    assert report["base_revision"] == base and report["head_revision"] == head
    assert [entry["path"] for entry in report["files"]] == ["catalog.py"]
    matches = {test["path"]: test["reason"] for test in report["files"][0]["tests"]}
    assert set(matches) == {"tests/unit/test_catalog.py", "tests/test_checkout.py"}
    assert "test_checkout_products" in matches["tests/test_checkout.py"]
    assert "future" not in matches["tests/test_checkout.py"]
    assert "dirty" not in matches["tests/test_checkout.py"]
    markdown_path = tmp_path / "reports" / "changed-tests.md"

    result = _run_cli(
        "--repo",
        str(repository),
        "--base",
        base,
        "--head",
        head,
        "--markdown",
        str(markdown_path),
    )

    assert result.returncode == 0, result.stderr
    markdown = markdown_path.read_text(encoding="utf-8")
    for evidence in (
        "catalog.py",
        "tests/unit/test_catalog.py",
        "tests/test_checkout.py",
        "test_checkout_products",
    ):
        assert evidence in result.stdout
        assert evidence in markdown
    for excluded in ("test_future", "test_dirty_checkout"):
        assert excluded not in result.stdout
        assert excluded not in markdown


def test_changed_files_map_handles_git_states_and_changed_test_itself(
    tmp_path: Path,
) -> None:
    repository, _ = _sample_repository(tmp_path / "project")
    (repository / "catalog.py").unlink()
    (repository / "staged.py").write_text(
        "def staged_operation():\n    return 1\n", encoding="utf-8"
    )
    _git(repository, "add", "staged.py")
    (repository / "untracked.py").write_text(
        "def untracked_operation():\n    return 1\n", encoding="utf-8"
    )
    (repository / "tests" / "test_unrelated.py").write_text(
        "def test_unrelated():\n    assert not False\n", encoding="utf-8"
    )

    report = analyze(repository, working_tree=True)
    files = {entry["path"]: entry for entry in report["files"]}
    assert {path: entry["status"] for path, entry in files.items()} == {
        "catalog.py": "D",
        "staged.py": "A",
        "untracked.py": "?",
        "tests/test_unrelated.py": "M",
    }
    assert {test["path"] for test in files["catalog.py"]["tests"]} == {
        "tests/unit/test_catalog.py",
        "tests/test_checkout.py",
    }
    assert files["tests/test_unrelated.py"]["tests"] == [
        {
            "path": "tests/test_unrelated.py",
            "reason": "该变更文件本身是 Python 测试文件。",
        }
    ]
    for path in ("staged.py", "untracked.py"):
        assert files[path]["tests"] == []
        assert "未找到" in files[path]["reason"]
