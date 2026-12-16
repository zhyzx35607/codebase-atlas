"""通过正式 Atlas CLI 冒烟检查 Git 公开接口差异报告。"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout.strip()


def _commit(repository: Path, message: str) -> None:
    _git(repository, "add", "src")
    _git(repository, "commit", "--quiet", "-m", message)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-api-change-") as temporary:
        temporary_root = Path(temporary)
        project = temporary_root / "sample-api"
        source = project / "src" / "sample_api" / "api.py"
        source.parent.mkdir(parents=True)

        _git(project, "init", "--quiet")
        _git(project, "config", "user.name", "Atlas Fixture")
        _git(project, "config", "user.email", "fixture@localhost")

        source.write_text(
            "def revised_api(value: str) -> str:\n"
            "    return value\n"
            "\n"
            "def removed_api(item_id: int) -> str:\n"
            "    return str(item_id)\n",
            encoding="utf-8",
        )
        _commit(project, "建立接口基准")

        source.write_text(
            "def revised_api(value: str, *, strict: bool = False) -> str:\n"
            "    return value\n"
            "\n"
            "def added_api(name: str) -> str:\n"
            "    return name\n",
            encoding="utf-8",
        )
        _commit(project, "更新公开接口")

        output = temporary_root / "reports" / "api-change.md"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "atlas",
                "api-diff",
                "HEAD~1",
                "HEAD",
                "--repo",
                str(project),
                "--format",
                "markdown",
                "--output",
                str(output),
            ],
            cwd=REPOSITORY,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )

        if not output.is_file():
            raise AssertionError(f"CLI 没有生成 Markdown 报告：{output}")
        report = output.read_text(encoding="utf-8")
        expected = (
            "新增",
            "删除",
            "签名变化",
            "sample_api.api.added_api",
            "sample_api.api.removed_api",
            "sample_api.api.revised_api",
            "def revised_api(value: str) -> str",
            "def revised_api(value: str, *, strict: bool=False) -> str",
            "src/sample_api/api.py:1",
            "src/sample_api/api.py:4",
        )
        missing = [item for item in expected if item not in report]
        if missing:
            raise AssertionError(f"Markdown 报告缺少 {missing!r}：\n{report}")

    print(
        "公开接口差异冒烟通过：新增、删除、签名变化、源码位置及 Markdown 文件均已核对。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
