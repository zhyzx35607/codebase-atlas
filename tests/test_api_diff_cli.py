from __future__ import annotations

import re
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


def test_api_diff_cli_fails_for_unresolvable_versions(tmp_path: Path) -> None:
    workspace = Path(__file__).parents[1]
    repository = tmp_path / "sample-api"
    source = repository / "src" / "sample_api" / "api.py"
    source.parent.mkdir(parents=True)
    _git(repository, "init", "--quiet")
    _git(repository, "config", "user.name", "Atlas Fixture")
    _git(repository, "config", "user.email", "fixture@localhost")
    source.write_text("def public_api() -> None:\n    pass\n", encoding="utf-8")
    _git(repository, "add", "src")
    _git(repository, "commit", "--quiet", "-m", "建立接口基准")

    output = tmp_path / "reports" / "api-change.md"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "api-diff",
            "missing-version",
            "HEAD",
            "--repo",
            str(repository),
            "--output",
            str(output),
        ],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert "missing-version" in result.stderr
    assert not output.exists()


def test_api_diff_cli_reports_public_changes_with_source_locations(
    tmp_path: Path,
) -> None:
    workspace = Path(__file__).parents[1]
    repository = tmp_path / "sample-api"
    source = repository / "src" / "sample_api" / "api.py"
    source.parent.mkdir(parents=True)
    _git(repository, "init", "--quiet")
    _git(repository, "config", "user.name", "Atlas Fixture")
    _git(repository, "config", "user.email", "fixture@localhost")

    source.write_text(
        "def revised_item(value: str) -> str:\n"
        "    return value\n"
        "\n"
        "def removed_item(item_id: int) -> str:\n"
        "    return str(item_id)\n"
        "\n"
        "class Client:\n"
        "    def fetch(self, item_id: int) -> str:\n"
        "        return str(item_id)\n"
        "\n"
        "class LegacyClient:\n"
        "    pass\n",
        encoding="utf-8",
    )
    _git(repository, "add", "src")
    _git(repository, "commit", "--quiet", "-m", "建立基准接口")

    source.write_text(
        "def revised_item(value: str, *, strict: bool = False) -> str:\n"
        "    return value\n"
        "\n"
        "def added_item(name: str) -> str:\n"
        "    return name\n"
        "\n"
        "class Client:\n"
        "    def fetch(self, item_id: int, *, timeout: int = 3) -> str:\n"
        "        return str(item_id)\n"
        "\n"
        "class NewClient:\n"
        "    pass\n",
        encoding="utf-8",
    )
    _git(repository, "add", "src")
    _git(repository, "commit", "--quiet", "-m", "更新公开接口")
    _git(
        repository,
        "remote",
        "add",
        "origin",
        "https://github.com/example/sample-api.git",
    )

    report = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "api-diff",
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

    for expected in (
        "新增",
        "删除",
        "签名变化",
        "added_item",
        "removed_item",
        "revised_item",
        "Client.fetch",
        "LegacyClient",
        "NewClient",
        "src/sample_api/api.py",
    ):
        assert expected in report
    assert re.search(r"src/sample_api/api\.py:\d+", report)
    assert "https://github.com/example/sample-api/blob/" in report
    assert "#L" in report

    terminal_report = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "api-diff",
            "HEAD~1",
            "HEAD",
            "--repo",
            str(repository),
            "--format",
            "terminal",
        ],
        cwd=workspace,
        check=True,
        capture_output=True,
        text=True,
    ).stdout

    for expected in (
        "公开接口差异报告",
        f"仓库：{repository.resolve()}",
        "比较：HEAD~1（",
        "→ HEAD（",
        "变化：6 项",
        "[新增]",
        "[删除]",
        "[签名变化]",
        "added_item",
        "removed_item",
        "revised_item",
        "Client.fetch",
        "LegacyClient",
        "NewClient",
        "def revised_item(value: str) -> str",
        "def revised_item(value: str, *, strict: bool=False) -> str",
    ):
        assert expected in terminal_report
    assert re.search(r"src/sample_api/api\.py:\d+", terminal_report)


def test_api_diff_cli_respects_rust_visibility_and_type_signatures(
    tmp_path: Path,
) -> None:
    workspace = Path(__file__).parents[1]
    repository = tmp_path / "rust-api"
    repository.mkdir()
    _git(repository, "init", "--quiet")
    _git(repository, "config", "user.name", "Atlas Fixture")
    _git(repository, "config", "user.email", "fixture@localhost")

    sources = {
        "src/lib.rs": "pub mod visible;\nmod private;\npub(crate) mod crate_only;\n",
        "src/visible.rs": (
            "pub struct Item { pub value: i32 }\n"
            "pub enum State { Ready, Waiting }\n"
            "pub trait Reader { fn read(&self, id: i32) -> String; }\n"
            "pub fn public_fn(value: i32) {}\n"
            "pub(crate) fn crate_fn() {}\n"
            "pub fn removed_api() {}\n"
        ),
        "src/private.rs": "pub fn private_module_api() {}\n",
        "src/crate_only.rs": "pub fn crate_module_api() {}\n",
    }
    for path, content in sources.items():
        target = repository / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _git(repository, "add", "src")
    _git(repository, "commit", "--quiet", "-m", "建立 Rust 接口基准")

    revised = {
        "src/lib.rs": sources["src/lib.rs"],
        "src/visible.rs": (
            "pub struct Item { pub value: i64 }\n"
            "pub enum State { Ready, Waiting, Finished }\n"
            "pub trait Reader { fn read(&self, id: i64) -> String; }\n"
            "pub fn public_fn(value: i32, strict: bool) {}\n"
            "pub(crate) fn crate_fn() {}\n"
            "pub fn added_api() {}\n"
        ),
        "src/private.rs": "pub fn private_module_api() {}\n",
        "src/crate_only.rs": "pub fn crate_module_api() {}\n",
    }
    for path, content in revised.items():
        (repository / path).write_text(content, encoding="utf-8")
    _git(repository, "add", "src")
    _git(repository, "commit", "--quiet", "-m", "更新 Rust 公开接口")

    report = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "api-diff",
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

    for expected in (
        "Item",
        "i32",
        "i64",
        "State",
        "Finished",
        "Reader.read",
        "public_fn",
        "added_api",
        "removed_api",
        "file://",
    ):
        assert expected in report
    for hidden in ("private_module_api", "crate_module_api", "crate_fn"):
        assert hidden not in report
