"""Smoke-test the installed CLI's Mermaid module graph and parse diagnostics."""

from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
DEFAULT_PROJECT = REPOSITORY / "examples" / "module_graph" / "sample_project"


def _run(
    command: list[str], *, cwd: Path, environment: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=cwd,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
    )
    if result.returncode:
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{shlex.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _assert_mermaid_edge(diagram: str) -> None:
    labels = {
        node_id: label.split(" · ", 1)[0]
        for node_id, label in re.findall(
            r'^\s*(n\d+)\["([^"]+)"\]$', diagram, re.MULTILINE
        )
    }
    arrows = re.findall(r"^\s*(n\d+) --> (n\d+)\s*$", diagram, re.MULTILINE)
    edges = {(labels[source], labels[target]) for source, target in arrows}
    expected_edge = ("sample_app.app", "sample_app.catalog")
    if expected_edge not in edges:
        raise AssertionError(
            f"Mermaid 缺少跨模块依赖边 {expected_edge[0]} → {expected_edge[1]}：\n"
            f"{diagram}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--project",
        type=Path,
        default=DEFAULT_PROJECT,
        help=f"要分析的示例项目（默认：{DEFAULT_PROJECT}）",
    )
    arguments = parser.parse_args()
    project = arguments.project.expanduser().resolve()
    if not project.is_dir():
        parser.error(f"项目目录不存在：{project}")

    temporary_parent = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
    with tempfile.TemporaryDirectory(
        prefix="atlas-module-graph-", dir=temporary_parent
    ) as temporary:
        root = Path(temporary)
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        environment.pop("PYTHONHOME", None)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["PYTHONNOUSERSITE"] = "1"
        environment["PIP_CACHE_DIR"] = str(root / "pip-cache")
        environment["UV_CACHE_DIR"] = str(root / "uv-cache")
        for variable in ("TMPDIR", "TEMP", "TMP"):
            environment[variable] = str(root)

        distribution = root / "wheelhouse"
        _run(
            ["uv", "build", "--out-dir", str(distribution)],
            cwd=REPOSITORY,
            environment=environment,
        )
        wheels = sorted(distribution.glob("codebase_atlas-*.whl"))
        if len(wheels) != 1:
            raise AssertionError(f"预期构建一个 wheel，实际找到：{wheels!r}")

        virtual_environment = root / "venv"
        _run(
            [sys.executable, "-m", "venv", str(virtual_environment)],
            cwd=root,
            environment=environment,
        )
        scripts = virtual_environment / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        atlas = scripts / ("atlas.exe" if os.name == "nt" else "atlas")
        _run(
            [
                str(python),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-input",
                "--no-cache-dir",
                str(wheels[0]),
            ],
            cwd=root,
            environment=environment,
        )
        if not atlas.is_file():
            raise AssertionError(f"安装后没有生成正式 CLI 入口：{atlas}")

        mermaid_output = root / "module-graph.mmd"
        result = _run(
            [
                str(atlas),
                "dependency-map",
                str(project),
                "--format",
                "mermaid",
                "--out",
                str(mermaid_output),
            ],
            cwd=root,
            environment=environment,
        )
        if not mermaid_output.is_file():
            raise AssertionError("dependency-map --out 没有生成 Mermaid 文件")
        _assert_mermaid_edge(mermaid_output.read_text(encoding="utf-8"))
        expected_diagnostic = (
            "依赖图未完整分析",
            "sample_app/parse_failure.py",
            "SyntaxError",
        )
        missing = [item for item in expected_diagnostic if item not in result.stderr]
        if missing:
            raise AssertionError(
                f"stderr 缺少失败文件诊断片段 {missing!r}：\n{result.stderr}"
            )

    print("已安装 CLI 模块图冒烟通过：跨模块依赖边与语法错误文件诊断均正确。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
