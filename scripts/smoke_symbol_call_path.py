"""通过正式 Atlas CLI 检查两个函数之间的静态调用路径。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _cli_command() -> list[str]:
    if (REPOSITORY / "src" / "codebase_atlas" / "__main__.py").is_file():
        return [sys.executable, "-m", "codebase_atlas"]
    for executable in ("codebase-atlas", "atlas"):
        path = shutil.which(executable)
        if path:
            return [path]
    uv = shutil.which("uv")
    if uv:
        return [uv, "run", "atlas"]
    return [sys.executable, "-m", "atlas"]


def _environment() -> dict[str, str]:
    environment = os.environ.copy()
    source = str(REPOSITORY / "src")
    current = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = os.pathsep.join(
        item for item in (source, current) if item
    )
    return environment


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        env=_environment(),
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


def _write_project(project: Path) -> None:
    targets = project / "app" / "targets"
    targets.mkdir(parents=True)
    (project / "app" / "__init__.py").write_text("", encoding="utf-8")
    (targets / "__init__.py").write_text("", encoding="utf-8")
    (targets / "alpha.py").write_text(
        "def process(value):\n    return value + 1\n", encoding="utf-8"
    )
    (targets / "beta.py").write_text(
        "def process(value):\n    return value - 1\n", encoding="utf-8"
    )
    (project / "app" / "flows.py").write_text(
        "from app.targets.alpha import process as alpha_process\n"
        "from app.targets.beta import process as beta_process\n"
        "\n"
        "def leaf(value):\n    return value\n"
        "\n"
        "def left(value):\n    return leaf(value)\n"
        "\n"
        "def right(value):\n    return leaf(value + 1)\n"
        "\n"
        "def start(value):\n    return left(value) + right(value)\n"
        "\n"
        "def call_alpha(value):\n    return alpha_process(value)\n"
        "\n"
        "def call_beta(value):\n    return beta_process(value)\n",
        encoding="utf-8",
    )


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-symbol-call-path-", dir=temporary_root
    ) as temporary:
        project = Path(temporary) / "project"
        project.mkdir()
        _write_project(project)
        index = Path(temporary) / "atlas-index"
        _run(_cli_command() + ["scan", str(project), "--out", str(index)])

        branched = _run(
            _cli_command()
            + [
                "symbol-call-path",
                str(project),
                "--atlas",
                str(index / "index.json"),
                "--from-symbol",
                "app.flows.start",
                "--to-symbol",
                "app.flows.leaf",
                "--max-depth",
                "3",
                "--format",
                "json",
            ]
        )
        report = json.loads(branched.stdout)
        paths = report["paths"]
        routes = {tuple(node["qualname"] for node in path["nodes"]) for path in paths}
        if routes != {
            ("start", "left", "leaf"),
            ("start", "right", "leaf"),
        }:
            raise AssertionError(f"分支调用路径不正确：{routes!r}")
        expected_edges = {
            ("app/flows.py", 8, "leaf(value)"),
            ("app/flows.py", 11, "leaf(value + 1)"),
            ("app/flows.py", 14, "left(value)"),
            ("app/flows.py", 14, "right(value)"),
        }
        actual_edges = set()
        for path in paths:
            for node in path["nodes"]:
                source_path = project / node["path"]
                source_lines = source_path.read_text(encoding="utf-8").splitlines()
                if not 1 <= node["line"] <= len(source_lines):
                    raise AssertionError(f"节点行号超出源码范围：{node!r}")
                source = node["source"].strip().splitlines()
                if (
                    not source
                    or source[0].strip() != source_lines[node["line"] - 1].strip()
                ):
                    raise AssertionError(f"节点源码片段与行号不符：{node!r}")
            for edge in path["edges"]:
                source_path = project / edge["path"]
                source_lines = source_path.read_text(encoding="utf-8").splitlines()
                if not 1 <= edge["line"] <= len(source_lines):
                    raise AssertionError(f"调用行号超出源码范围：{edge!r}")
                if edge["source"] not in source_lines[edge["line"] - 1]:
                    raise AssertionError(f"调用语句与源码行不符：{edge!r}")
                actual_edges.add((edge["path"], edge["line"], edge["source"]))
        if actual_edges != expected_edges:
            raise AssertionError(f"路径调用点与预期不符：{actual_edges!r}")

        disambiguated = _run(
            _cli_command()
            + [
                "symbol-call-path",
                str(project),
                "--atlas",
                str(index),
                "--from-symbol",
                "app.flows.call_alpha",
                "--to-file",
                "app/targets/alpha.py",
                "--to-line",
                "1",
                "--format",
                "json",
            ]
        )
        alpha_report = json.loads(disambiguated.stdout)
        if (
            not alpha_report["found"]
            or len(alpha_report["paths"]) != 1
            or alpha_report["paths"][0]["nodes"][-1]["path"] != "app/targets/alpha.py"
            or alpha_report["paths"][0]["edges"][0]["source"] != "alpha_process(value)"
        ):
            raise AssertionError(f"导入别名调用路径不正确：{alpha_report!r}")
        alpha_edge = alpha_report["paths"][0]["edges"][0]
        alpha_source = (project / alpha_edge["path"]).read_text(encoding="utf-8")
        if (
            alpha_edge["source"]
            not in alpha_source.splitlines()[alpha_edge["line"] - 1]
        ):
            raise AssertionError(f"同名函数的文件位置或调用语句不正确：{alpha_edge!r}")

    print("符号调用路径冒烟通过：已核对分支、导入别名、行号和调用语句。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
