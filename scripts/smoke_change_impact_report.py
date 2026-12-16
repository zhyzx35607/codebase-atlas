"""Smoke-check the indexed Git change-to-module impact report CLI."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _environment() -> dict[str, str]:
    environment = os.environ.copy()
    source = str(REPOSITORY / "src")
    current = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = os.pathsep.join(
        item for item in (source, current) if item
    )
    return environment


def _run_cli(*arguments: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "atlas", *arguments]
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        env=_environment(),
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if result.returncode:
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _run_expected_failure(*arguments: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "atlas", *arguments]
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        env=_environment(),
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if result.returncode == 0:
        raise AssertionError(
            f"命令应以错误状态退出：{' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout.strip()


def _commit(repository: Path, message: str) -> str:
    _git(repository, "add", "--all")
    _git(repository, "commit", "--quiet", "-m", message)
    return _git(repository, "rev-parse", "HEAD")


def _write_fixture(project: Path) -> Path:
    app = project / "app"
    app.mkdir(parents=True)
    (app / "__init__.py").write_text("", encoding="utf-8")
    target = app / "pricing.py"
    target.write_text(
        "def calculate_price(amount):\n    return amount * 1.0\n",
        encoding="utf-8",
    )
    (app / "checkout.py").write_text(
        "from app.pricing import calculate_price\n"
        "\n"
        "def checkout(amount):\n"
        "    return calculate_price(amount)\n",
        encoding="utf-8",
    )
    (app / "api.py").write_text(
        "from app.checkout import checkout\n"
        "\n"
        "def handle_request(amount):\n"
        "    return checkout(amount)\n",
        encoding="utf-8",
    )
    (app / "isolated.py").write_text(
        "def isolated(value):\n    return value\n",
        encoding="utf-8",
    )
    return target


def _assert_contains(output: str, *expected: str) -> None:
    missing = [item for item in expected if item not in output]
    if missing:
        raise AssertionError(f"报告缺少 {missing!r}：\n{output}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-change-module-impact-") as temporary:
        root = Path(temporary)
        project = root / "project"
        project.mkdir()
        _git(project, "init", "--quiet", "--template=")
        _git(project, "config", "user.name", "Atlas Smoke")
        _git(project, "config", "user.email", "atlas-smoke@example.invalid")
        target = _write_fixture(project)
        base = _commit(project, "建立模块依赖链")

        target.write_text(
            "def calculate_price(amount):\n    return amount * 1.2\n",
            encoding="utf-8",
        )
        head = _commit(project, "更新价格计算")

        index = root / "atlas-index"
        _run_cli("scan", str(project), "--out", str(index))
        index_file = index / "index.json"
        if not index_file.is_file():
            raise AssertionError(f"scan 没有生成索引：{index_file}")

        markdown_path = root / "reports" / "change-module-impact.md"
        _run_cli(
            "change-module-impact",
            "--repo",
            str(project),
            "--base",
            base,
            "--head",
            head,
            "--atlas",
            str(index),
            "--format",
            "markdown",
            "--out",
            str(markdown_path),
        )
        if not markdown_path.is_file():
            raise AssertionError("change-module-impact 没有写出 Markdown 报告")
        _assert_contains(
            markdown_path.read_text(encoding="utf-8"),
            "# 模块变更影响",
            "`app.pricing`",
            "`app.checkout`",
            "`app.api`",
            "依赖路径：`app.api` → `app.checkout` → `app.pricing`",
            "`app/pricing.py`",
        )

        missing_index = _run_expected_failure(
            "change-module-impact",
            "--repo",
            str(project),
            "--file",
            "app/pricing.py",
            "--atlas",
            str(root / "missing-index"),
        )
        _assert_contains(
            f"{missing_index.stdout}\n{missing_index.stderr}",
            "索引文件不存在",
            "scan",
        )

        no_impact = _run_cli(
            "change-module-impact",
            "--repo",
            str(project),
            "--file",
            "app/isolated.py",
            "--atlas",
            str(index),
            "--format",
            "markdown",
        ).stdout
        _assert_contains(no_impact, "未发现依赖变更模块的下游模块。")

        unmatched = _run_cli(
            "change-module-impact",
            "--repo",
            str(project),
            "--file",
            "docs/guide.md",
            "--atlas",
            str(index),
            "--format",
            "markdown",
        ).stdout
        _assert_contains(
            unmatched,
            "docs/guide.md",
            "未找到与变更文件匹配的模块。",
        )

    print(
        "变更模块影响冒烟通过：真实 Git 差异、Atlas 索引、下游依赖链、"
        "Markdown、缺失索引及未匹配/无影响提示均已核对。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
