"""通过正式 Atlas CLI 冒烟检查 Python 与 Rust API 变更评审。"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
FIXTURE = REPOSITORY / "examples" / "api_change_review"


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "--no-optional-locks", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    return result.stdout.strip()


def _commit_fixture(repository: Path, revision: str) -> None:
    source = repository / "src"
    if source.exists():
        shutil.rmtree(source)
    shutil.copytree(FIXTURE / revision / "src", source)
    _git(repository, "add", "--", "src")
    _git(repository, "commit", "--quiet", "-m", f"API 变更评审示例版本：{revision}")
    _git(repository, "tag", revision)


def _run_cli(*arguments: str) -> str:
    command = [sys.executable, "-m", "atlas", "api-diff", *arguments]
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if result.returncode != 0:
        raise AssertionError(
            f"CLI 命令失败（{result.returncode}）：{' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result.stdout


def _assert_contains(report: str, expected: tuple[str, ...], label: str) -> None:
    missing = [item for item in expected if item not in report]
    if missing:
        raise AssertionError(f"{label}缺少 {missing!r}：\n{report}")


def main() -> int:
    with tempfile.TemporaryDirectory(
        prefix="atlas-api-change-review-", dir=os.environ.get("TMPDIR") or None
    ) as temporary:
        temporary_root = Path(temporary)
        project = temporary_root / "api-review"
        project.mkdir()
        _git(project, "init", "--quiet", "--template=")
        _git(project, "config", "user.name", "Atlas Smoke")
        _git(project, "config", "user.email", "atlas-smoke@example.invalid")
        _git(project, "config", "commit.gpgsign", "false")
        _commit_fixture(project, "before")
        _commit_fixture(project, "after")

        base_command = ("before", "after", "--repo", str(project))
        terminal = _run_cli(*base_command, "--format", "terminal")
        _assert_contains(
            terminal,
            (
                "公开接口差异报告",
                "[新增]",
                "[删除]",
                "[签名变化]",
                "estimate_tax",
                "legacy_total",
                "get_item",
                "ItemQuote",
                "src/catalog.py",
                "src/api.rs",
            ),
            "终端报告",
        )

        output = temporary_root / "reports" / "api-change-review.md"
        _run_cli(*base_command, "--format", "markdown", "--output", str(output))
        if not output.is_file():
            raise AssertionError(f"CLI 没有生成 Markdown 报告：{output}")
        markdown = output.read_text(encoding="utf-8")
        _assert_contains(
            markdown,
            (
                "# 公开接口差异报告",
                "新增",
                "删除",
                "签名变化",
                "estimate_tax",
                "legacy_total",
                "get_item",
                "ItemQuote",
                "src/catalog.py:",
                "src/api.rs:",
            ),
            "Markdown 报告",
        )

    print(
        "API 变更评审冒烟通过：api-diff before after 已核对终端新增、删除、签名变化，"
        "Python/Rust 接口及 Markdown 导出。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
