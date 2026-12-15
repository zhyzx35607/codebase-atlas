#!/usr/bin/env python3

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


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
    result = subprocess.run(
        command,
        cwd=_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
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


def main() -> None:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir())).expanduser()
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="git-changed-symbols-", dir=temporary_root
    ) as temporary:
        repository = Path(temporary) / "shop"
        base, head = _initialize_repository(repository)

        output = _run_cli(repository, base, head, json_output=True)
        _check_diff_report(json.loads(output))

        terminal = _run_cli(repository, base, head, json_output=False)
        for expected in (
            "修改 src/shop/pricing.py",
            "新增 src/shop/campaign.py",
            "删除 src/shop/legacy.py",
            "未映射到符号",
            "campaign_rate",
        ):
            assert expected in terminal, f"terminal report misses {expected!r}"

        unchanged = json.loads(_run_cli(repository, base, base, json_output=True))
        assert unchanged["data"]["files"] == []
        unchanged_terminal = _run_cli(repository, base, base, json_output=False)
        assert "没有发现差异文件" in unchanged_terminal

        print(
            "git-changed-symbols 冒烟验证通过：函数修改、新增与删除文件、"
            "未映射行、变更方向及 base=head 空差异均已核对。"
        )


if __name__ == "__main__":
    main()
