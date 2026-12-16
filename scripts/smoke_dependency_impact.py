"""End-to-end smoke check for module dependency impact reports."""

from __future__ import annotations

import json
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
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode == 0:
        raise AssertionError(
            f"命令应以错误状态退出：{' '.join(command)}\nstdout:\n{result.stdout}"
        )
    return result


def _write_fixture(project: Path) -> None:
    app = project / "app"
    app.mkdir()
    (app / "__init__.py").write_text("", encoding="utf-8")
    (app / "target.py").write_text(
        "def calculate(value):\n    return value + 1\n",
        encoding="utf-8",
    )
    (app / "client.py").write_text(
        "from app.target import calculate\n"
        "\n"
        "def run(value):\n"
        "    return calculate(value)\n",
        encoding="utf-8",
    )
    (app / "orphan.py").write_text(
        "def isolated(value):\n    return value\n",
        encoding="utf-8",
    )
    unindexed = project / "node_modules" / "vendor"
    unindexed.mkdir(parents=True)
    (unindexed / "hidden.py").write_text(
        "def hidden(value):\n    return value\n", encoding="utf-8"
    )


def _assert_text_report(report: str) -> None:
    for expected in (
        "app.target",
        "app.client",
        "app/client.py:1",
        "app/client.py:4",
        "calculate(value)",
    ):
        if expected not in report:
            raise AssertionError(f"模块影响文本报告缺少 {expected!r}：\n{report}")
    if not any(label in report.lower() for label in ("导入", "import")):
        raise AssertionError(f"模块影响报告没有标明导入证据：\n{report}")
    if not any(label in report.lower() for label in ("调用", "call")):
        raise AssertionError(f"模块影响报告没有标明调用证据：\n{report}")


def _assert_missing_hint(
    result: subprocess.CompletedProcess[str], selector: str
) -> None:
    output = f"{result.stdout}\n{result.stderr}"
    for expected in (selector, "app.target"):
        if expected not in output:
            raise AssertionError(f"缺少 {expected!r} 的明确未索引提示：\n{output}")
    if not any(word in output for word in ("候选", "使用", "路径", "索引")):
        raise AssertionError(f"错误信息没有提供可操作的提示：\n{output}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-dependency-impact-") as temporary:
        root = Path(temporary)
        project = root / "project"
        project.mkdir()
        _write_fixture(project)

        index = project / ".atlas"
        _run_cli("scan", str(project), "--out", str(index))
        index_file = index / "index.json"
        if not index_file.is_file():
            raise AssertionError("scan 没有生成 .atlas/index.json")
        indexed_paths = json.loads(index_file.read_text(encoding="utf-8"))
        if "app/target.py" not in index_file.read_text(encoding="utf-8"):
            raise AssertionError(f"scan 索引没有包含 app/target.py：{indexed_paths!r}")
        if "node_modules/vendor/hidden.py" in index_file.read_text(encoding="utf-8"):
            raise AssertionError("scan 不应把 node_modules 中的模块写入索引")

        text = _run_cli("module-impact", str(project), "app.target").stdout
        _assert_text_report(text)

        markdown_path = root / "reports" / "module-impact.md"
        _run_cli(
            "module-impact",
            str(project),
            "app.target",
            "--format",
            "markdown",
            "--out",
            str(markdown_path),
        )
        if not markdown_path.is_file():
            raise AssertionError("module-impact --out 没有写出 Markdown 报告")
        markdown = markdown_path.read_text(encoding="utf-8")
        for expected in (
            "app.target",
            "app.client",
            "app/client.py:1",
            "app/client.py:4",
        ):
            if expected not in markdown:
                raise AssertionError(f"Markdown 报告缺少 {expected!r}：\n{markdown}")

        orphan = _run_cli("module-impact", str(project), "app.orphan").stdout
        if "app.orphan" not in orphan:
            raise AssertionError(f"空依赖方报告没有包含目标模块：\n{orphan}")
        if "app.client" in orphan or "app.target" in orphan:
            raise AssertionError(f"空依赖方报告错误包含其他模块：\n{orphan}")

        missing = _run_expected_failure(
            "module-impact", str(project), "app.not_a_real_module"
        )
        _assert_missing_hint(missing, "app.not_a_real_module")
        unindexed = _run_expected_failure(
            "module-impact", str(project), "node_modules/vendor/hidden.py"
        )
        _assert_missing_hint(unindexed, "node_modules/vendor/hidden.py")

    print(
        "模块依赖影响冒烟通过：真实 CLI 索引、导入与调用位置、Markdown、"
        "空依赖方和缺失/未索引模块提示均已核对。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
