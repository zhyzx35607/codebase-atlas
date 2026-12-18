"""Smoke-check the indexed Git change-to-module impact report CLI."""

from __future__ import annotations

import json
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
    docs = project / "docs"
    docs.mkdir()
    (docs / "guide.md").write_text("# 使用说明\n", encoding="utf-8")
    return target


def _assert_contains(output: str, *expected: str) -> None:
    missing = [item for item in expected if item not in output]
    if missing:
        raise AssertionError(f"报告缺少 {missing!r}：\n{output}")


def _report_data(output: str) -> dict[str, object]:
    try:
        value = json.loads(output)
    except ValueError as error:
        raise AssertionError(f"JSON 报告无法解析：\n{output}") from error
    if not isinstance(value, dict):
        raise AssertionError(f"JSON 报告不是对象：{value!r}")
    # Accept the direct report shape and the standard ``{"data": ...}`` envelope.
    data = value.get("data", value)
    if not isinstance(data, dict):
        raise AssertionError(f"JSON 报告数据不是对象：{data!r}")
    return data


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

        text_result = _run_cli(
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
            "text",
        )
        _assert_contains(
            text_result.stdout,
            "变更文件（1）",
            "app/pricing.py",
            "受影响下游模块（2）",
            "app.checkout",
            "app.api",
            "依赖路径：app.api → app.checkout → app.pricing",
        )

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
        )

        json_result = _run_cli(
            "change-module-impact",
            "--repo",
            str(project),
            "--file",
            "app/pricing.py",
            "--atlas",
            str(index),
            "--format",
            "json",
        )
        report = _report_data(json_result.stdout)
        changed_files = report.get("changed_files")
        if changed_files != ["app/pricing.py"]:
            raise AssertionError(f"JSON 报告的变更文件不正确：{changed_files!r}")
        changed_modules = report.get("changed_modules")
        if not isinstance(changed_modules, list) or not any(
            isinstance(module, dict) and module.get("id") == "app.pricing"
            for module in changed_modules
        ):
            raise AssertionError(f"JSON 报告缺少 app.pricing：{changed_modules!r}")
        impacts = report.get("impacts")
        if not isinstance(impacts, list):
            raise AssertionError(f"JSON 报告缺少 impacts 数组：{report!r}")
        impact_ids = {
            impact.get("module", {}).get("id")
            for impact in impacts
            if isinstance(impact, dict) and isinstance(impact.get("module"), dict)
        }
        if not {"app.checkout", "app.api"}.issubset(impact_ids):
            raise AssertionError(f"JSON 报告缺少下游模块：{impact_ids!r}")
        api_impact = next(
            impact
            for impact in impacts
            if isinstance(impact, dict)
            and isinstance(impact.get("module"), dict)
            and impact["module"].get("id") == "app.api"
        )
        if api_impact.get("path") != ["app.api", "app.checkout", "app.pricing"]:
            raise AssertionError(f"JSON 报告的依赖路径不正确：{api_impact!r}")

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

        missing_file = _run_expected_failure(
            "change-module-impact",
            "--repo",
            str(project),
            "--file",
            "app/missing.py",
            "--atlas",
            str(index),
        )
        _assert_contains(
            f"{missing_file.stdout}\n{missing_file.stderr}",
            "文件不存在",
            "app/missing.py",
        )

        outside_file = root / "outside.py"
        outside_file.write_text("value = 1\n", encoding="utf-8")
        outside = _run_expected_failure(
            "change-module-impact",
            "--repo",
            str(project),
            "--file",
            str(outside_file),
            "--atlas",
            str(index),
        )
        _assert_contains(
            f"{outside.stdout}\n{outside.stderr}",
            "仓库",
            "内",
            str(outside_file),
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
            "text",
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
            "text",
        ).stdout
        _assert_contains(
            unmatched,
            "docs/guide.md",
            "未找到与变更文件匹配的模块。",
        )

    print(
        "变更模块影响冒烟通过：真实 Git 差异、Atlas 索引、下游依赖链、"
        "文本/Markdown/JSON 输出、缺失索引、非法路径及未匹配/无影响提示均已核对。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
