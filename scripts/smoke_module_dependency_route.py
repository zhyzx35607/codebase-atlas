"""通过正式 Atlas CLI 检查模块依赖路径、相对导入和循环依赖。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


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
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return environment


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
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
        rendered = " ".join(command)
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{rendered}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _write_project(project: Path) -> None:
    package = project / "app" / "pkg"
    package.mkdir(parents=True)
    files = {
        project / "app" / "__init__.py": "",
        package / "__init__.py": "",
        package / "source.py": (
            "from .branch_one import route as first_route\n"
            "from .branch_two import route as second_route\n"
        ),
        package / "branch_one.py": "from .target import finish\n",
        package / "branch_two.py": "from .cycle_a import relay\n",
        package / "cycle_a.py": "from .cycle_b import relay\n",
        package / "cycle_b.py": (
            "from .cycle_a import loop\nfrom .target import finish\n"
        ),
        package / "target.py": "# dependency route target\n",
        package / "isolated.py": "# disconnected module\n",
    }
    for path, contents in files.items():
        path.write_text(contents, encoding="utf-8")


def _assert_node_location(node: dict[str, Any], project: Path) -> None:
    path_value = node.get("path")
    if not isinstance(path_value, str) or not path_value:
        raise AssertionError(f"模块节点缺少项目相对路径：{node!r}")
    source_path = project / path_value
    if not source_path.is_file():
        raise AssertionError(f"模块节点路径不存在：{node!r}")
    source_lines = source_path.read_text(encoding="utf-8").splitlines()
    line = node.get("lineno", node.get("line", 1))
    if not isinstance(line, int) or not 1 <= line <= max(1, len(source_lines)):
        raise AssertionError(f"模块节点行号超出源码范围：{node!r}")
    snippet = node.get("source")
    if snippet:
        first_line = str(snippet).splitlines()[0].strip()
        if first_line and first_line != source_lines[line - 1].strip():
            raise AssertionError(f"模块节点源码片段与行号不符：{node!r}")


def _assert_route(
    report: dict[str, Any],
    project: Path,
    expected_path: tuple[str, ...],
    expected_edges: tuple[tuple[str, int, str], ...],
) -> None:
    path = report.get("path")
    if tuple(path or ()) != expected_path:
        raise AssertionError(f"模块依赖路径不正确：{path!r}")
    source = report.get("source")
    target = report.get("target")
    if not isinstance(source, dict) or not isinstance(target, dict):
        raise AssertionError(f"路径报告缺少起点或终点节点：{report!r}")
    if source.get("id") != expected_path[0] or target.get("id") != expected_path[-1]:
        raise AssertionError(f"路径端点与模块 ID 不符：{report!r}")
    _assert_node_location(source, project)
    _assert_node_location(target, project)

    edges = report.get("edges")
    if not isinstance(edges, list) or len(edges) != max(0, len(expected_path) - 1):
        raise AssertionError(f"路径边数量不正确：{edges!r}")
    if len(edges) != len(expected_edges):
        raise AssertionError(f"路径边位置数据数量不正确：{edges!r}")
    adjacent = list(zip(expected_path, expected_path[1:]))
    actual_pairs = []
    for edge, expected_location in zip(edges, expected_edges, strict=True):
        if not isinstance(edge, dict):
            raise AssertionError(f"路径边不是对象：{edge!r}")
        pair = (edge.get("source"), edge.get("target"))
        actual_pairs.append(pair)
        if pair not in adjacent:
            raise AssertionError(f"路径边不是相邻模块：{edge!r}")
        path, line, statement = expected_location
        if (edge.get("path"), edge.get("line"), edge.get("statement")) != (
            path,
            line,
            statement,
        ):
            raise AssertionError(f"路径边导入位置不正确：{edge!r}")
        source_path = project / path
        source_lines = source_path.read_text(encoding="utf-8").splitlines()
        if (
            not 1 <= line <= len(source_lines)
            or source_lines[line - 1].strip() != statement
        ):
            raise AssertionError(f"路径边源码与行号不符：{edge!r}")
    if actual_pairs != adjacent:
        raise AssertionError(f"路径边顺序不正确：{actual_pairs!r}")


def _query(
    project: Path,
    source: str,
    target: str,
) -> dict[str, Any]:
    result = _run(
        _cli_command()
        + [
            "module-route",
            str(project),
            source,
            target,
            "--format",
            "json",
        ]
    )
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise AssertionError(f"module-route 未输出 JSON：{result.stdout!r}") from error
    if not isinstance(report, dict):
        raise AssertionError(f"module-route JSON 根对象类型不正确：{report!r}")
    return report


def _query_text(project: Path, source: str, target: str) -> str:
    return _run(_cli_command() + ["module-route", str(project), source, target]).stdout


def _assert_text_route(
    contents: str,
    expected_path: tuple[str, ...],
    expected_edges: tuple[tuple[str, int, str], ...],
) -> None:
    pairs = zip(expected_path, expected_path[1:], strict=False)
    for (source, target), (path, line, statement) in zip(
        pairs, expected_edges, strict=True
    ):
        expected_step = f"  {source} → {target}（{path}:{line}，{statement}）"
        if expected_step not in contents:
            raise AssertionError(
                f"文本路径缺少导入位置 {expected_step!r}：{contents!r}"
            )


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-module-dependency-route-", dir=temporary_root
    ) as temporary:
        root = Path(temporary)
        project = root / "project"
        project.mkdir()
        _write_project(project)

        shortest_path = ("app.pkg.source", "app.pkg.branch_one", "app.pkg.target")
        shortest_edges = (
            ("app/pkg/source.py", 1, "from .branch_one import route as first_route"),
            ("app/pkg/branch_one.py", 1, "from .target import finish"),
        )
        shortest = _query(project, "app/pkg/source.py", "app/pkg/target.py")
        _assert_route(
            shortest,
            project,
            shortest_path,
            shortest_edges,
        )
        if shortest.get("diagnostics"):
            raise AssertionError(f"可达路径不应有诊断信息：{shortest!r}")
        _assert_text_route(
            _query_text(project, "app/pkg/source.py", "app/pkg/target.py"),
            shortest_path,
            shortest_edges,
        )

        cyclic = _query(project, "app.pkg.cycle_a", "app.pkg.target")
        cyclic_path = ("app.pkg.cycle_a", "app.pkg.cycle_b", "app.pkg.target")
        cyclic_edges = (
            ("app/pkg/cycle_a.py", 1, "from .cycle_b import relay"),
            ("app/pkg/cycle_b.py", 2, "from .target import finish"),
        )
        _assert_route(
            cyclic,
            project,
            cyclic_path,
            cyclic_edges,
        )
        _assert_text_route(
            _query_text(project, "app.pkg.cycle_a", "app.pkg.target"),
            cyclic_path,
            cyclic_edges,
        )
        if len(set(cyclic["path"])) != len(cyclic["path"]):
            raise AssertionError(f"循环依赖导致路径重复访问节点：{cyclic!r}")

        missing = _query(project, "app.pkg.source", "app.pkg.isolated")
        if missing.get("path") != [] or missing.get("edges") != []:
            raise AssertionError(f"无路径查询应返回空路径和空边：{missing!r}")
        diagnostics = missing.get("diagnostics")
        if not isinstance(diagnostics, list) or not diagnostics:
            raise AssertionError(f"无路径查询应返回诊断信息：{missing!r}")
        if "仅覆盖可静态解析到项目内 Python 模块的导入" not in diagnostics[0]:
            raise AssertionError(f"无路径诊断缺少分析范围说明：{missing!r}")

    print("模块依赖路径冒烟通过：已核对相对导入、最短候选路径、循环依赖和无路径诊断。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
