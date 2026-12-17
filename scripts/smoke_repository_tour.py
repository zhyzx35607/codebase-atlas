"""Verify repository-tour output through the real CLI and temporary Git repos."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPOSITORY = Path(__file__).resolve().parents[1]


def _run(command: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        part
        for part in (
            str(REPOSITORY),
            str(REPOSITORY / "src"),
            environment.get("PYTHONPATH", ""),
        )
        if part
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    result = subprocess.run(
        command,
        cwd=cwd,
        env=environment,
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


def _write(project: Path, relative_path: str, content: str) -> None:
    target = project / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _initialize_git(project: Path, *, commit: bool = True) -> None:
    _run(["git", "init", "--quiet"], cwd=project)
    if not commit:
        return
    _run(["git", "config", "user.name", "Atlas Smoke Test"], cwd=project)
    _run(["git", "config", "user.email", "atlas-smoke@example.invalid"], cwd=project)
    _run(["git", "add", "."], cwd=project)
    _run(["git", "commit", "--quiet", "-m", "初始化冒烟测试仓库"], cwd=project)


def _tour(project: Path, output_format: str) -> tuple[str, dict[str, Any] | None]:
    result = _run(
        [
            sys.executable,
            "-m",
            "atlas",
            "repository-tour",
            str(project),
            "--format",
            output_format,
        ],
        cwd=project,
    )
    if output_format == "json":
        return result.stdout, json.loads(result.stdout)
    return result.stdout, None


def _assert_populated_repository(project: Path) -> None:
    markdown, _ = _tour(project, "markdown")
    json_output, report = _tour(project, "json")
    if report is None:
        raise AssertionError("JSON 导览没有返回报告数据")

    modules = {module["id"] for module in report["modules"]}
    expected_modules = {"sample_app.api", "sample_app.storage"}
    if not expected_modules <= modules:
        raise AssertionError(f"JSON 导览缺少模块：{expected_modules - modules}")

    dependencies = {
        (edge["source"], edge["target"]): edge for edge in report["dependencies"]
    }
    edge = dependencies.get(("sample_app.api", "sample_app.storage"))
    if edge is None or "import" not in edge["kinds"]:
        raise AssertionError("JSON 导览缺少 api 到 storage 的导入依赖")

    entry_paths = {entry["path"] for entry in report["entrypoints"]}
    if "main.py" not in entry_paths:
        raise AssertionError(f"JSON 导览没有识别 main.py 入口：{entry_paths}")

    for expected in (
        "sample_app.api",
        "sample_app.storage",
        "main.py",
        "## 模块依赖",
        "## 关键入口",
    ):
        if expected not in markdown:
            raise AssertionError(
                f"Markdown 导览缺少预期内容 {expected!r}：\n{markdown}"
            )
    if not json_output.endswith("\n"):
        raise AssertionError("JSON 导览应以换行符结尾")


def _assert_empty_repository(project: Path) -> None:
    output, report = _tour(project, "json")
    if report is None:
        raise AssertionError("空仓 JSON 导览没有返回报告数据")
    if report["modules"] or report["dependencies"] or report["entrypoints"]:
        raise AssertionError("空仓不应产生模块、依赖或入口点")
    for notice in ("未发现可索引的源码模块。", "未识别到常见项目入口点。"):
        if notice not in report["notices"] or notice not in output:
            raise AssertionError(f"空仓 JSON 导览缺少中文提示 {notice!r}")

    markdown, _ = _tour(project, "markdown")
    if "未识别到常见项目入口点。" not in markdown:
        raise AssertionError(f"空仓 Markdown 导览缺少无入口中文提示：\n{markdown}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-repository-tour-") as temporary:
        root = Path(temporary)
        project = root / "sample-project"
        project.mkdir()
        _write(project, "sample_app/__init__.py", '"""Sample package."""\n')
        _write(
            project,
            "sample_app/api.py",
            "from sample_app.storage import load_item\n\n"
            "def get_item(item_id: int) -> int:\n"
            "    return load_item(item_id)\n",
        )
        _write(
            project,
            "sample_app/storage.py",
            "def load_item(item_id: int) -> int:\n    return item_id\n",
        )
        _write(
            project,
            "main.py",
            "from sample_app.api import get_item\n\n"
            "def main() -> int:\n"
            "    return get_item(1)\n",
        )
        _initialize_git(project)
        _assert_populated_repository(project)

        empty_project = root / "empty-project"
        empty_project.mkdir()
        _initialize_git(empty_project, commit=False)
        _assert_empty_repository(empty_project)

    print("仓库导览冒烟通过：Git 样例、模块依赖、入口、Markdown、JSON 和空仓中文提示。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
