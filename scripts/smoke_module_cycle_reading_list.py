"""Verify module-cycle reading-list output through an isolated installed CLI."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

REPOSITORY = Path(__file__).resolve().parents[1]


class CycleEdge(NamedTuple):
    source: str
    target: str
    path: str
    line: int
    statement: str

    @property
    def location(self) -> str:
        return f"{self.path}:{self.line}"


EXPECTED_CYCLE = (
    CycleEdge(
        "app.alpha",
        "app.beta",
        "app/alpha.py",
        1,
        "from app.beta import VALUE",
    ),
    CycleEdge(
        "app.beta",
        "app.gamma",
        "app/beta.py",
        1,
        "from app.gamma import VALUE",
    ),
    CycleEdge(
        "app.gamma",
        "app.alpha",
        "app/gamma.py",
        1,
        "from app.alpha import VALUE",
    ),
)
SECOND_CYCLE = (
    CycleEdge(
        "app.alpha",
        "app.delta",
        "app/alpha.py",
        3,
        "from app.delta import VALUE",
    ),
    CycleEdge(
        "app.delta",
        "app.alpha",
        "app/delta.py",
        1,
        "from app.alpha import VALUE",
    ),
)
NON_CYCLE_MODULES = (
    "app.chain_one",
    "app.chain_two",
    "app.chain_three",
    "app.unrelated_one",
    "app.unrelated_two",
)


def _run(
    command: list[str],
    *,
    cwd: Path,
    environment: dict[str, str],
    expected_code: int = 0,
) -> subprocess.CompletedProcess[str]:
    print(f"$ {shlex.join(command)}", flush=True)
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
    if result.stdout:
        print(result.stdout, end="", flush=True)
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr, flush=True)
    if result.returncode != expected_code:
        raise RuntimeError(
            f"命令退出码为 {result.returncode}，预期 {expected_code}："
            f"{shlex.join(command)}"
        )
    return result


def _write_project(project: Path) -> dict[str, bytes]:
    files = {
        "app/__init__.py": "",
        "app/alpha.py": (
            "from app.beta import VALUE\n"
            "from app.chain_one import VALUE as CHAIN_VALUE\n"
            "from app.delta import VALUE\n"
        ),
        "app/beta.py": "from app.gamma import VALUE\n",
        "app/gamma.py": "from app.alpha import VALUE\n",
        "app/delta.py": "from app.alpha import VALUE\n",
        "app/chain_one.py": "from app.chain_two import VALUE\n",
        "app/chain_two.py": "from app.chain_three import VALUE\n",
        "app/chain_three.py": "VALUE = 3\n",
        "app/unrelated_one.py": "from app.unrelated_two import VALUE\n",
        "app/unrelated_two.py": "from app.unrelated_one import VALUE\n",
        "app/plain.py": "VALUE = 0\n",
    }
    snapshot: dict[str, bytes] = {}
    for relative_path, contents in files.items():
        path = project / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        encoded = contents.encode("utf-8")
        path.write_bytes(encoded)
        snapshot[relative_path] = encoded
    return snapshot


def _cycle_records(
    contents: str,
    label: str,
    cycles: tuple[tuple[CycleEdge, ...], ...] = (EXPECTED_CYCLE, SECOND_CYCLE),
) -> tuple[CycleEdge, ...]:
    lines = contents.splitlines()
    records: list[CycleEdge] = []
    expected_edges = tuple(edge for cycle in cycles for edge in cycle)
    reported_locations = re.findall(r"app/[\w./-]+\.py:\d+", contents)
    expected_locations = [edge.location for edge in expected_edges]
    if sorted(reported_locations) != sorted(expected_locations):
        raise AssertionError(
            f"{label} 的边位置集合不精确：{reported_locations!r}；"
            f"预期 {expected_locations!r}\n{contents}"
        )
    for expected in expected_edges:
        edge_line = next(
            (
                line
                for line in lines
                if expected.location in line
                and expected.source in line
                and expected.target in line
                and line.find(expected.source) < line.find(expected.target)
            ),
            None,
        )
        if edge_line is None:
            raise AssertionError(
                f"{label} 缺少有向边 {expected.source} → {expected.target} "
                f"及确认位置 {expected.location}：\n{contents}"
            )
        records.append(expected)

    normalized = contents.replace("->", "→")
    for cycle in cycles:
        cycle_sequence = " → ".join([cycle[0].source] + [edge.target for edge in cycle])
        if cycle_sequence not in normalized:
            raise AssertionError(
                f"{label} 未列出闭合的有向循环 {cycle_sequence!r}：\n{contents}"
            )
    unexpected = [module for module in NON_CYCLE_MODULES if module in contents]
    if unexpected:
        raise AssertionError(f"{label} 包含非闭环模块：{unexpected!r}\n{contents}")
    return tuple(records)


def _assert_source_locations(project: Path) -> None:
    for edge in (*EXPECTED_CYCLE, *SECOND_CYCLE):
        source_lines = (project / edge.path).read_text(encoding="utf-8").splitlines()
        if (
            edge.line > len(source_lines)
            or source_lines[edge.line - 1].strip() != edge.statement
        ):
            raise AssertionError(
                f"预期位置 {edge.location} 与夹具导入语句不符：{edge.statement!r}"
            )


def _assert_no_cycle(contents: str) -> None:
    lowered = contents.casefold()
    if not contents.strip():
        raise AssertionError("无循环模块查询输出为空")
    english_no_cycle = re.search(r"\bno(?: dependency)? cycles?\b", lowered)
    chinese_no_cycle = re.search(
        r"(?:未发现|没有|无)[^\n]*(?:循环|环)|不在[^\n]*(?:循环|环)",
        contents,
    )
    if english_no_cycle is None and chinese_no_cycle is None:
        raise AssertionError(f"无循环模块查询未明确报告无循环：\n{contents}")
    mentioned = [
        module
        for module in (
            "app.plain",
            *NON_CYCLE_MODULES,
            "app.alpha",
            "app.beta",
            "app.gamma",
            "app.delta",
        )
        if module in contents
    ]
    if mentioned != ["app.plain"]:
        raise AssertionError(f"无循环输出包含意外模块数据：{mentioned!r}\n{contents}")


def _assert_sources_unchanged(project: Path, original: dict[str, bytes]) -> None:
    current = {
        path.relative_to(project).as_posix(): path.read_bytes()
        for path in project.rglob("*")
        if path.is_file()
    }
    if current != original:
        changed = sorted(
            relative_path
            for relative_path in original.keys() | current.keys()
            if original.get(relative_path) != current.get(relative_path)
        )
        raise AssertionError(f"分析期间项目源码字节发生变化：{changed!r}")
    expected_directories = {
        parent.as_posix()
        for relative_path in original
        for parent in Path(relative_path).parents
        if parent != Path(".")
    }
    current_directories = {
        path.relative_to(project).as_posix()
        for path in project.rglob("*")
        if path.is_dir()
    }
    if current_directories != expected_directories:
        raise AssertionError("分析期间项目目录结构发生变化")


def main() -> int:
    temporary_base = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()).resolve()
    if temporary_base.is_relative_to(REPOSITORY):
        temporary_base = Path(tempfile.gettempdir()).resolve()
    if temporary_base.is_relative_to(REPOSITORY):
        raise RuntimeError(f"TMPDIR 必须位于源码仓库外：{temporary_base}")
    temporary_base.mkdir(parents=True, exist_ok=True)

    uv = shutil.which("uv")
    if uv is None:
        raise RuntimeError("构建隔离安装包需要 uv，请先安装 uv。")

    with tempfile.TemporaryDirectory(
        prefix="atlas-module-cycle-reading-list-", dir=temporary_base
    ) as temporary:
        root = Path(temporary).resolve()
        outside = root / "outside-workspace"
        wheelhouse = root / "wheelhouse"
        virtual_environment = root / "venv"
        outside.mkdir()
        wheelhouse.mkdir()

        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        environment.pop("PYTHONHOME", None)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["PIP_CACHE_DIR"] = str(root / "pip-cache")
        environment["UV_CACHE_DIR"] = str(root / "uv-cache")
        environment["XDG_CACHE_HOME"] = str(root / "xdg-cache")
        for variable in ("TMPDIR", "TEMP", "TMP"):
            environment[variable] = str(root)

        print(f"工作目录（源码仓库外）：{outside}")
        print("从当前源码仓库构建 wheel 并安装到临时虚拟环境……")
        _run(
            [
                uv,
                "build",
                "--wheel",
                "--no-create-gitignore",
                "--out-dir",
                str(wheelhouse),
                str(REPOSITORY),
            ],
            cwd=outside,
            environment=environment,
        )
        wheels = sorted(wheelhouse.glob("*.whl"))
        if len(wheels) != 1:
            raise AssertionError(f"预期生成一个 wheel，实际找到：{wheels!r}")

        _run(
            [sys.executable, "-m", "venv", str(virtual_environment)],
            cwd=outside,
            environment=environment,
        )
        scripts_directory = "Scripts" if os.name == "nt" else "bin"
        executable_name = "atlas.exe" if os.name == "nt" else "atlas"
        python_name = "python.exe" if os.name == "nt" else "python"
        scripts = virtual_environment / scripts_directory
        atlas = scripts / executable_name
        python = scripts / python_name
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
            cwd=outside,
            environment=environment,
        )
        if not atlas.is_file():
            raise AssertionError(f"安装后没有生成 Atlas CLI：{atlas}")

        project = root / "fixture-project"
        project.mkdir()
        original_sources = _write_project(project)
        _assert_source_locations(project)

        print("使用已安装的 atlas 命令检查闭环、方向和源码位置……")
        text_report = _run(
            [str(atlas), "module-cycles", str(project), "app.alpha"],
            cwd=outside,
            environment=environment,
        ).stdout
        text_records = _cycle_records(text_report, "文本报告")
        if text_records != (*EXPECTED_CYCLE, *SECOND_CYCLE):
            raise AssertionError(f"文本报告的循环数据不正确：{text_records!r}")

        markdown_path = root / "reports" / "module-cycles.md"
        _run(
            [
                str(atlas),
                "module-cycles",
                str(project),
                "app.alpha",
                "--format",
                "markdown",
                "--out",
                str(markdown_path),
            ],
            cwd=outside,
            environment=environment,
        )
        if not markdown_path.is_file():
            raise AssertionError(f"Markdown 报告未写出：{markdown_path}")
        markdown_report = markdown_path.read_text(encoding="utf-8")
        markdown_records = _cycle_records(markdown_report, "Markdown 报告")
        if markdown_records != text_records:
            raise AssertionError(
                "Markdown 导出与文本报告的闭环数据不一致："
                f"{markdown_records!r} != {text_records!r}"
            )

        limited_report = _run(
            [str(atlas), "module-cycles", str(project), "app.alpha", "--limit", "1"],
            cwd=outside,
            environment=environment,
        ).stdout
        _cycle_records(limited_report, "截断报告", (EXPECTED_CYCLE,))
        if "结果已截断：最多显示 1 个循环。" not in limited_report:
            raise AssertionError(f"限量输出未明确报告截断：\n{limited_report}")
        if "app.delta" in limited_report:
            raise AssertionError(f"限量输出混入第二个循环：\n{limited_report}")

        for forbidden_output in (
            project / "app/alpha.py",
            project / "reports/cycles.md",
        ):
            rejected = _run(
                [
                    str(atlas),
                    "module-cycles",
                    str(project),
                    "app.alpha",
                    "--format",
                    "markdown",
                    "--out",
                    str(forbidden_output),
                ],
                cwd=outside,
                environment=environment,
                expected_code=2,
            )
            if "报告输出路径必须位于被分析项目目录之外" not in rejected.stderr:
                raise AssertionError(
                    f"项目内导出未明确说明只读限制：\n{rejected.stderr}"
                )

        no_cycle_report = _run(
            [str(atlas), "module-cycles", str(project), "app.plain"],
            cwd=outside,
            environment=environment,
        ).stdout
        _assert_no_cycle(no_cycle_report)
        _assert_sources_unchanged(project, original_sources)

    print(
        "模块循环阅读清单冒烟通过：闭环方向、path:line、非闭环排除、"
        "结果截断、Markdown 一致性、无循环输出、源码不变和只读导出均已核对。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
