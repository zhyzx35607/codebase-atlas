"""通过真实 CLI 冒烟检查模块依赖文本、Mermaid 与无效模块提示。"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _run_cli(*arguments: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "atlas", *arguments]
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _write_fixture(project: Path) -> None:
    app = project / "app"
    app.mkdir()
    (app / "__init__.py").write_text("", encoding="utf-8")
    (app / "start.py").write_text(
        "import app.store\nimport app.pricing\n",
        encoding="utf-8",
    )
    (app / "store.py").write_text(
        "import app.storage\n",
        encoding="utf-8",
    )
    (app / "pricing.py").write_text("def quote():\n    return 0\n", encoding="utf-8")
    (app / "storage.py").write_text("def read():\n    return None\n", encoding="utf-8")
    (app / "unrelated.py").write_text(
        "def helper():\n    return None\n", encoding="utf-8"
    )


def _assert_text_dependencies(result: subprocess.CompletedProcess[str]) -> None:
    report = result.stdout.strip()
    if not report:
        raise AssertionError("module-deps 默认文本输出为空")
    if report.startswith(("{", "[")):
        raise AssertionError(f"module-deps 默认输出应为人类可读文本：{report!r}")
    for module_id in ("app.start", "app.store", "app.pricing"):
        if module_id not in report:
            raise AssertionError(f"文本依赖输出缺少 {module_id}：{report!r}")
    for module_id in ("app.storage", "app.unrelated"):
        if module_id in report:
            raise AssertionError(
                f"app.start 的直接依赖不应包含 {module_id}：{report!r}"
            )


def _assert_mermaid(output: Path) -> None:
    diagram = output.read_text(encoding="utf-8")
    header = diagram.lstrip().splitlines()[0].strip() if diagram.strip() else ""
    if header != "graph TD" and not header.startswith("flowchart "):
        raise AssertionError(f"Mermaid 输出应以 graph TD 或 flowchart 开头：{header!r}")
    node_ids = {
        label: node_id
        for node_id, label in re.findall(
            r'^\s*n(\d+)\["([^\"]+)"\]$', diagram, re.MULTILINE
        )
    }
    source = node_ids.get("app.start")
    if source is None:
        raise AssertionError(f"Mermaid 未包含起始模块标签：{diagram!r}")
    for dependency in ("app.store", "app.pricing"):
        target = node_ids.get(dependency)
        if target is None or not any(
            line.strip() == f"n{source} --> n{target}" for line in diagram.splitlines()
        ):
            raise AssertionError(
                f"Mermaid 缺少从 app.start 指向 {dependency} 的依赖边：{diagram!r}"
            )


def _assert_missing_module_hint(
    result: subprocess.CompletedProcess[str],
) -> None:
    output = f"{result.stdout}\n{result.stderr}"
    if result.returncode == 0:
        raise AssertionError("不存在的模块应使 module-deps 以错误状态退出")
    suggested_ids = ("app.start", "app.store", "app.pricing", "app.unrelated")
    if not any(module_id in output for module_id in suggested_ids):
        raise AssertionError(
            "不存在模块的提示应给出至少一个可用的精确模块 ID；"
            f"未在输出中找到建议：{output!r}"
        )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-module-deps-") as temporary:
        project = Path(temporary) / "project"
        project.mkdir()
        _write_fixture(project)

        text_result = _run_cli("module-deps", str(project), "app.start")
        _assert_text_dependencies(text_result)

        mermaid_output = Path(temporary) / "deps.mmd"
        _run_cli(
            "module-deps",
            str(project),
            "app.start",
            "--format",
            "mermaid",
            "--out",
            str(mermaid_output),
        )
        if not mermaid_output.is_file():
            raise AssertionError("module-deps --out 没有写出 Mermaid 文件")
        _assert_mermaid(mermaid_output)

        missing = subprocess.run(
            [
                sys.executable,
                "-m",
                "atlas",
                "module-deps",
                str(project),
                "app.not_a_real_module",
            ],
            cwd=REPOSITORY,
            check=False,
            capture_output=True,
            text=True,
        )
        _assert_missing_module_hint(missing)

    print("模块依赖图冒烟通过：文本直接依赖、Mermaid 方向与无效模块提示均已核对。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
