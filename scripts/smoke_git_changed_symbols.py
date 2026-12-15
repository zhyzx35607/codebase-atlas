#!/usr/bin/env python3

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

_ROOT = Path(__file__).resolve().parents[1]


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _repository_state(repository: Path) -> dict[str, str]:
    diff = subprocess.run(
        ["git", "-C", str(repository), "diff", "--quiet", "HEAD", "--"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert diff.returncode == 0, (
        "测试仓库工作区不应有差异："
        f"git diff --quiet HEAD -- 返回 {diff.returncode}"
    )
    tracked = _git(repository, "ls-files", "-s")
    return {
        "branch": _git(repository, "rev-parse", "--abbrev-ref", "HEAD"),
        "head": _git(repository, "rev-parse", "HEAD"),
        "status": _git(
            repository, "status", "--porcelain=v1", "--untracked-files=all"
        ),
        "tracked": tracked,
        "tracked_sha256": hashlib.sha256(tracked.encode("utf-8")).hexdigest(),
        "diff_quiet": "通过",
    }


def _run_repository_command(
    repository: Path,
    command: list[str],
    *,
    label: str,
    stdout: Callable[[str], Any] | None = None,
) -> Any:
    before = _repository_state(repository)
    result = subprocess.run(
        command,
        cwd=_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    after = _repository_state(repository)
    assert after == before, f"{label} 修改了测试仓库 Git 状态：{before!r} -> {after!r}"
    if stdout is None:
        return result.stdout
    return stdout(result.stdout)


def _run_cli(repository: Path, base: str, head: str, *, json_output: bool) -> str:
    command = [
        sys.executable,
        "-m",
        "atlas",
        "git-changed-symbols",
        "--repo",
        str(repository),
        "--base",
        base,
        "--head",
        head,
    ]
    if json_output:
        command.extend(["--format", "json"])
    return _run_repository_command(
        repository,
        command,
        label=f"git-changed-symbols {base} -> {head}",
    )


def _run_scan(repository: Path, index: Path) -> str:
    assert not index.is_relative_to(repository), "索引输出必须位于被测仓库之外"
    command = [
        sys.executable,
        "-m",
        "atlas",
        "scan",
        str(repository),
        "--out",
        str(index),
    ]
    output = _run_repository_command(repository, command, label="atlas scan")
    index_json = index / "index.json"
    assert index_json.is_file(), f"索引文件不存在：{index_json}"
    data = json.loads(index_json.read_text(encoding="utf-8"))
    assert data.get("modules"), "真实索引没有记录模块"
    return output


def _run_help(command: list[str]) -> str:
    result = subprocess.run(
        [*command, "git-changed-symbols", "--help"],
        cwd=_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "用法：" in result.stdout
    for marker in ("基准版本", "目标版本", "仓库目录", "输出格式"):
        assert marker in result.stdout
    return result.stdout


def _file_record(report: dict[str, Any], path: str) -> dict[str, Any]:
    matches = [file for file in report["data"]["files"] if file["path"] == path]
    assert len(matches) == 1, f"expected one report entry for {path!r}"
    return matches[0]


def _changes(file: dict[str, Any], change: str) -> list[dict[str, Any]]:
    return [record for record in file["changes"] if record["change"] == change]


def _owner_names(change: dict[str, Any]) -> set[str]:
    return {symbol["qualname"] for symbol in change["symbols"]}


def _initialize_repository(repository: Path) -> tuple[str, str]:
    repository.mkdir()
    _git(repository, "init", "--quiet", "--initial-branch=main")
    _git(repository, "config", "user.name", "Atlas Smoke")
    _git(repository, "config", "user.email", "atlas-smoke@example.invalid")

    pricing = repository / "src" / "shop" / "pricing.py"
    pricing.parent.mkdir(parents=True)
    pricing.write_text(
        "def calculate_discount(amount):\n    return amount * 0.1\n",
        encoding="utf-8",
    )
    legacy = repository / "src" / "shop" / "legacy.py"
    legacy.write_text(
        "def legacy_rate():\n    return 0.05\n",
        encoding="utf-8",
    )
    _git(repository, "add", "src/shop/pricing.py", "src/shop/legacy.py")
    _git(repository, "commit", "--quiet", "-m", "建立折扣与旧版费率模块")
    base = _git(repository, "rev-parse", "HEAD")

    pricing.write_text(
        "def calculate_discount(amount):\n    return amount * 0.2\n",
        encoding="utf-8",
    )
    (repository / "src" / "shop" / "legacy.py").unlink()
    campaign = repository / "src" / "shop" / "campaign.py"
    campaign.write_text(
        "# This module-level note has no symbol owner.\n"
        "CAMPAIGN_NAME = 'winter'\n"
        "\n"
        "def campaign_rate():\n"
        "    return 0.25\n",
        encoding="utf-8",
    )
    _git(repository, "add", "-A")
    _git(repository, "commit", "--quiet", "-m", "调整折扣、新增活动并删除旧版费率")
    head = _git(repository, "rev-parse", "HEAD")
    return base, head


def _check_diff_report(report: dict[str, Any]) -> None:
    assert report["schema"] == "codebase-atlas.git-changed-symbols.v1"
    files = report["data"]["files"]
    assert {file["path"] for file in files} == {
        "src/shop/pricing.py",
        "src/shop/campaign.py",
        "src/shop/legacy.py",
    }

    pricing = _file_record(report, "src/shop/pricing.py")
    assert pricing["status"] == "M"
    assert pricing["added"] == 1 and pricing["deleted"] == 1
    (old_return,) = _changes(pricing, "deleted")
    assert old_return["line"] == 2
    assert old_return["content"] == "    return amount * 0.1"
    assert "calculate_discount" in _owner_names(old_return)
    (new_return,) = _changes(pricing, "added")
    assert new_return["line"] == 2
    assert new_return["content"] == "    return amount * 0.2"
    assert "calculate_discount" in _owner_names(new_return)

    campaign = _file_record(report, "src/shop/campaign.py")
    assert campaign["status"] == "A"
    assert campaign["added"] == 5 and campaign["deleted"] == 0
    assert not _changes(campaign, "deleted")
    campaign_lines = _changes(campaign, "added")
    assert [record["line"] for record in campaign_lines] == [1, 2, 3, 4, 5]
    unowned_line = next(
        record
        for record in campaign_lines
        if record["content"] == "# This module-level note has no symbol owner."
    )
    assert unowned_line["symbols"] == []
    function_line = next(record for record in campaign_lines if record["line"] == 5)
    assert "campaign_rate" in _owner_names(function_line)

    legacy = _file_record(report, "src/shop/legacy.py")
    assert legacy["status"] == "D"
    assert legacy["added"] == 0 and legacy["deleted"] == 2
    assert not _changes(legacy, "added")
    legacy_lines = _changes(legacy, "deleted")
    assert [record["line"] for record in legacy_lines] == [1, 2]
    assert all("legacy_rate" in _owner_names(record) for record in legacy_lines)


def _check_reverse_diff_report(report: dict[str, Any]) -> None:
    assert report["schema"] == "codebase-atlas.git-changed-symbols.v1"
    pricing = _file_record(report, "src/shop/pricing.py")
    assert pricing["status"] == "M"
    assert pricing["added"] == 1 and pricing["deleted"] == 1
    (deleted_return,) = _changes(pricing, "deleted")
    (added_return,) = _changes(pricing, "added")
    assert deleted_return["content"] == "    return amount * 0.2"
    assert added_return["content"] == "    return amount * 0.1"
    assert "calculate_discount" in _owner_names(deleted_return)
    assert "calculate_discount" in _owner_names(added_return)

    campaign = _file_record(report, "src/shop/campaign.py")
    assert campaign["status"] == "D"
    assert campaign["added"] == 0 and campaign["deleted"] == 5
    campaign_lines = _changes(campaign, "deleted")
    assert [record["line"] for record in campaign_lines] == [1, 2, 3, 4, 5]
    unowned_line = next(
        record
        for record in campaign_lines
        if record["content"] == "# This module-level note has no symbol owner."
    )
    assert unowned_line["symbols"] == []
    function_line = next(record for record in campaign_lines if record["line"] == 5)
    assert "campaign_rate" in _owner_names(function_line)

    legacy = _file_record(report, "src/shop/legacy.py")
    assert legacy["status"] == "A"
    assert legacy["added"] == 2 and legacy["deleted"] == 0
    legacy_lines = _changes(legacy, "added")
    assert [record["line"] for record in legacy_lines] == [1, 2]
    assert all("legacy_rate" in _owner_names(record) for record in legacy_lines)


def main() -> None:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir())).expanduser()
    temporary_root.mkdir(parents=True, exist_ok=True)
    help_commands = (
        [sys.executable, "-m", "atlas"],
        ["uv", "run", "atlas"],
        ["uv", "run", "codebase-atlas"],
    )
    for command in help_commands:
        _run_help(command)

    with tempfile.TemporaryDirectory(
        prefix="git-changed-symbols-", dir=temporary_root
    ) as temporary:
        root = Path(temporary)
        repository = root / "shop"
        index = root / "atlas-index"
        base, head = _initialize_repository(repository)
        initial_state = _repository_state(repository)
        assert initial_state["branch"] == "main"

        _run_scan(repository, index)
        forward_output = _run_cli(repository, base, head, json_output=True)
        _check_diff_report(json.loads(forward_output))

        forward_terminal = _run_cli(repository, base, head, json_output=False)
        for expected in (
            "修改 src/shop/pricing.py",
            "新增 src/shop/campaign.py",
            "删除 src/shop/legacy.py",
            "未映射到符号",
            "campaign_rate",
        ):
            assert expected in forward_terminal, f"terminal report misses {expected!r}"

        reverse_output = _run_cli(repository, head, base, json_output=True)
        _check_reverse_diff_report(json.loads(reverse_output))
        reverse_terminal = _run_cli(repository, head, base, json_output=False)
        for expected in (
            "修改 src/shop/pricing.py",
            "删除 src/shop/campaign.py",
            "新增 src/shop/legacy.py",
            "未映射到符号",
            "campaign_rate",
        ):
            assert expected in reverse_terminal, f"reverse report misses {expected!r}"

        unchanged = json.loads(_run_cli(repository, base, base, json_output=True))
        assert unchanged["data"]["files"] == []
        unchanged_terminal = _run_cli(repository, base, base, json_output=False)
        assert "没有发现差异文件" in unchanged_terminal

        final_state = _repository_state(repository)
        assert final_state == initial_state
        print(f"临时 Git 仓库：{repository}")
        print(f"索引输出（仓库外）：{index / 'index.json'}")
        print(f"两次提交：base={base}，head={head}")
        print("比较方向：base → head、head → base，以及 base = head 空差异")
        print(
            "工作区与分支核验通过："
            f"分支={final_state['branch']}，HEAD={final_state['head']}，"
            f"status={final_state['status']!r}，"
            f"git diff --quiet HEAD --={final_state['diff_quiet']}，"
            f"git ls-files -s SHA256={final_state['tracked_sha256']}"
        )
        print(
            "git-changed-symbols 冒烟验证通过：真实 scan、修改/新增/删除文件、"
            "未映射行、正反比较方向及 CLI 入口帮助均已核对。"
        )


if __name__ == "__main__":
    main()
