"""Exercise module dependency paths through the public Atlas CLI."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from itertools import pairwise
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


def _run(command: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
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
    if check and result.returncode:
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _write_project(project: Path) -> None:
    package = project / "app"
    package.mkdir(parents=True)
    files = {
        "__init__.py": "",
        "entry.py": (
            "from .direct_peer import ready\n"
            "from .short_branch import finish as short_finish\n"
            "from .long_branch import start as long_start\n"
        ),
        "direct_peer.py": "ready = True\n",
        "short_branch.py": "from .result import finish\n",
        "long_branch.py": "from .long_hop import finish\n",
        "long_hop.py": "from .result import finish\n",
        "result.py": "def finish():\n    return None\n",
        "indirect_source.py": "from .relay import forward\n",
        "relay.py": "from .indirect_target import complete\n",
        "indirect_target.py": "def complete():\n    return None\n",
        "isolated.py": "def standalone():\n    return None\n",
    }
    for filename, contents in files.items():
        (package / filename).write_text(contents, encoding="utf-8")


def _source_snapshot(project: Path) -> dict[str, str]:
    return {
        path.relative_to(project).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(project.rglob("*.py"))
    }


def _query(project: Path, source: str, target: str) -> dict[str, Any]:
    result = _run(
        _cli_command()
        + ["module-route", str(project), source, target, "--format", "json"]
    )
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise AssertionError(f"module-route 未输出 JSON：{result.stdout!r}") from error
    if not isinstance(report, dict):
        raise TypeError(f"module-route JSON 根对象类型不正确：{report!r}")
    return report


def _assert_route(
    report: dict[str, Any],
    project: Path,
    expected_path: tuple[str, ...],
    expected_edges: tuple[tuple[str, int, str], ...],
) -> None:
    if tuple(report.get("path", ())) != expected_path:
        raise AssertionError(f"依赖路径不正确：{report!r}")
    edges = report.get("edges")
    if not isinstance(edges, list) or len(edges) != len(expected_edges):
        raise AssertionError(f"依赖边数量不正确：{report!r}")
    if [(edge.get("source"), edge.get("target")) for edge in edges] != list(
        pairwise(expected_path)
    ):
        raise AssertionError(f"路径边与模块顺序不一致：{edges!r}")

    for edge, (path, line, statement) in zip(edges, expected_edges, strict=True):
        if (edge.get("path"), edge.get("line"), edge.get("statement")) != (
            path,
            line,
            statement,
        ):
            raise AssertionError(f"路径边没有对应预期导入：{edge!r}")
        source = (project / path).read_text(encoding="utf-8").splitlines()
        if not 1 <= line <= len(source) or source[line - 1].strip() != statement:
            raise AssertionError(f"路径边未对应真实源码导入：{edge!r}")


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    temporary_root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(
        prefix="atlas-dependency-path-", dir=temporary_root
    ) as temporary:
        root = Path(temporary)
        project = root / "project"
        project.mkdir()
        _write_project(project)
        sources_before = _source_snapshot(project)

        index_dir = root / "index"
        scan = _run(_cli_command() + ["scan", str(project), "--out", str(index_dir)])
        index_path = index_dir / "index.json"
        if not index_path.is_file():
            raise AssertionError(f"scan 未生成索引：{scan.stdout}")
        indexed_modules = json.loads(index_path.read_text(encoding="utf-8")).get(
            "modules", []
        )
        indexed_ids = {module.get("id") for module in indexed_modules}
        expected_modules = {
            "app.entry",
            "app.direct_peer",
            "app.short_branch",
            "app.long_branch",
            "app.long_hop",
            "app.result",
            "app.indirect_source",
            "app.relay",
            "app.indirect_target",
            "app.isolated",
        }
        if not expected_modules <= indexed_ids:
            raise AssertionError(f"scan 索引缺少模块：{expected_modules - indexed_ids}")

        _assert_route(
            _query(project, "app.entry", "app.direct_peer"),
            project,
            ("app.entry", "app.direct_peer"),
            (("app/entry.py", 1, "from .direct_peer import ready"),),
        )
        _assert_route(
            _query(project, "app.indirect_source", "app.indirect_target"),
            project,
            ("app.indirect_source", "app.relay", "app.indirect_target"),
            (
                ("app/indirect_source.py", 1, "from .relay import forward"),
                ("app/relay.py", 1, "from .indirect_target import complete"),
            ),
        )
        _assert_route(
            _query(project, "app.entry", "app.result"),
            project,
            ("app.entry", "app.short_branch", "app.result"),
            (
                ("app/entry.py", 2, "from .short_branch import finish as short_finish"),
                ("app/short_branch.py", 1, "from .result import finish"),
            ),
        )

        reverse = _query(project, "app.result", "app.entry")
        if reverse.get("path") != [] or reverse.get("edges") != []:
            raise AssertionError(f"反向查询应为无路径：{reverse!r}")
        if reverse.get("diagnostics") != [
            (
                "无路径：当前已分析范围内未找到从 app.result 到 app.entry "
                "的静态导入依赖路径。分析范围仅覆盖可静态解析到项目内 Python 模块的导入。"
            )
        ]:
            raise AssertionError(f"反向查询应说明无路径原因：{reverse!r}")

        missing = _run(
            _cli_command()
            + [
                "module-route",
                str(project),
                "app.entry",
                "app.missing",
                "--format",
                "json",
            ],
            check=False,
        )
        if missing.returncode == 0 or "未找到模块：app.missing" not in missing.stderr:
            raise AssertionError(f"缺失模块查询应报错并给出模块名：{missing.stderr!r}")

        sources_after = _source_snapshot(project)
        if sources_after != sources_before:
            raise AssertionError("scan 或 module-route 修改了项目源码")

    print(
        "依赖路径冒烟通过：CLI scan/query、直接/间接最短路径、反向无路径和源码只读均已核对。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
