"""Exercise changed-file test mapping through the real Atlas CLI."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
SOURCE = "def calculate_discount(amount: float) -> float:\n    return amount * 0.1\n"
TEST = (
    "from pricing import calculate_discount\n"
    "\n"
    "def test_calculate_discount():\n"
    "    assert calculate_discount(100) == 10\n"
)


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    return result.stdout.strip()


def _commit(repository: Path, message: str) -> str:
    _git(repository, "add", "--all")
    _git(repository, "commit", "--quiet", "-m", message)
    return _git(repository, "rev-parse", "HEAD")


def _run_cli(repository: Path, *arguments: str) -> str:
    command = [
        sys.executable,
        "-m",
        "codebase_atlas",
        "changed-files-test-map",
        "--repo",
        str(repository),
        *arguments,
    ]
    environment = os.environ.copy()
    python_paths = [str(REPOSITORY / "src")]
    if environment.get("PYTHONPATH"):
        python_paths.append(environment["PYTHONPATH"])
    environment["PYTHONPATH"] = os.pathsep.join(python_paths)
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=environment,
        timeout=60,
    )
    if result.returncode:
        raise AssertionError(
            f"CLI command failed ({result.returncode}): {command!r}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result.stdout


def _check_mapping(output: str, label: str) -> None:
    for evidence in ("src/pricing.py", "tests/test_pricing.py", "calculate_discount"):
        assert evidence in output, f"{label} is missing {evidence!r}:\n{output}"


def main() -> int:
    with tempfile.TemporaryDirectory(
        prefix="atlas-changed-files-test-map-"
    ) as temporary:
        root = Path(temporary).resolve()
        repository = root / "sample-project"
        (repository / "src").mkdir(parents=True)
        (repository / "tests").mkdir()
        _git(repository, "init", "--quiet", "--template=")
        _git(repository, "config", "user.name", "Atlas Smoke")
        _git(repository, "config", "user.email", "atlas-smoke@example.invalid")
        _git(repository, "config", "commit.gpgsign", "false")

        source = repository / "src" / "pricing.py"
        source.write_text(SOURCE, encoding="utf-8")
        (repository / "tests" / "test_pricing.py").write_text(TEST, encoding="utf-8")
        base = _commit(repository, "添加定价代码和对应测试")

        updated_source = SOURCE.replace("0.1", "0.2")
        source.write_text(updated_source, encoding="utf-8")
        markdown_path = root / "reports" / "changed-files-test-map.md"
        stdout = _run_cli(
            repository,
            "--working-tree",
            "--markdown",
            str(markdown_path),
        )
        _check_mapping(stdout, "working-tree stdout")
        assert markdown_path.is_file(), f"CLI did not create Markdown: {markdown_path}"
        markdown = markdown_path.read_text(encoding="utf-8")
        _check_mapping(markdown, "working-tree Markdown")

        head = _commit(repository, "调整折扣计算")
        range_stdout = _run_cli(
            repository,
            "--base",
            base,
            "--head",
            head,
        )
        _check_mapping(range_stdout, "commit-range stdout")

    print("变更文件测试地图冒烟验证通过：工作区、提交范围映射和 Markdown 导出均正常。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
