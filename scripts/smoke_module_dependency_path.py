"""从隔离安装的正式 CLI 验证模块依赖路径。"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from itertools import pairwise
from pathlib import Path
from typing import Any

REPOSITORY = Path(__file__).resolve().parents[1]
RECORDS: list[dict[str, Any]] = []


def _sanitize(value: str, temporary_root: Path) -> str:
    return value.replace(str(temporary_root), "<TMPDIR>").replace(
        str(REPOSITORY), "<REPOSITORY>"
    )


def _run(
    command: list[str],
    *,
    cwd: Path,
    environment: dict[str, str],
    temporary_root: Path,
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
    RECORDS.append(
        {
            "command": _sanitize(shlex.join(command), temporary_root),
            "cwd": _sanitize(str(cwd), temporary_root),
            "exit_code": result.returncode,
            "stdout": _sanitize(result.stdout, temporary_root),
            "stderr": _sanitize(result.stderr, temporary_root),
        }
    )
    if result.returncode:
        command_text = _sanitize(shlex.join(command), temporary_root)
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{command_text}\n"
            f"stdout:\n{_sanitize(result.stdout, temporary_root)}\n"
            f"stderr:\n{_sanitize(result.stderr, temporary_root)}"
        )
    return result


def _write_project(project: Path) -> None:
    package = project / "shop"
    package.mkdir(parents=True)
    modules = {
        "__init__.py": "",
        "app.py": "from .catalog import PRICE\n",
        "checkout.py": "from .service import get_price\n",
        "service.py": "from .catalog import PRICE\n\ndef get_price():\n    return PRICE\n",
        "catalog.py": "PRICE = 12\n",
        "cycle_a.py": "from .cycle_b import relay\n",
        "cycle_b.py": "from .cycle_a import relay\nfrom .catalog import PRICE\n",
        "isolated.py": "VALUE = 0\n",
    }
    for filename, contents in modules.items():
        (package / filename).write_text(contents, encoding="utf-8")


def _assert_report_edges(
    report: dict[str, Any], scanned_modules: dict[str, dict[str, Any]]
) -> None:
    path = report.get("path")
    edges = report.get("edges")
    if not isinstance(path, list) or not isinstance(edges, list):
        raise AssertionError(f"路径报告结构无效：{report!r}")
    if len(edges) != max(0, len(path) - 1):
        raise AssertionError(f"路径跳数与边数量不一致：{report!r}")
    for (source, target), edge in zip(pairwise(path), edges, strict=True):
        if (edge.get("source"), edge.get("target")) != (source, target):
            raise AssertionError(f"路径边顺序不一致：{edge!r}")
        module = scanned_modules.get(source)
        if module is None:
            raise AssertionError(f"起点模块不在正式扫描索引中：{source}")
        imports = module.get("imports", [])
        if not any(
            imported.get("resolved") and imported.get("target") == target
            for imported in imports
        ):
            raise AssertionError(
                f"路径边不是扫描索引中的有向导入边：{source} → {target}"
            )


def _query(
    executable: Path,
    project: Path,
    source: str,
    target: str,
    *,
    cwd: Path,
    environment: dict[str, str],
    temporary_root: Path,
    scanned_modules: dict[str, dict[str, Any]],
    expected_path: list[str],
    expected_relationship: str,
) -> dict[str, Any]:
    result = _run(
        [
            str(executable),
            "module-route",
            str(project),
            source,
            target,
            "--format",
            "json",
        ],
        cwd=cwd,
        environment=environment,
        temporary_root=temporary_root,
    )
    report = json.loads(result.stdout)
    if report.get("path") != expected_path:
        raise AssertionError(f"最短依赖路径不正确：{report!r}")
    if report.get("relationship") != expected_relationship:
        raise AssertionError(f"依赖关系分类不正确：{report!r}")
    if report.get("hops") != (len(expected_path) - 1 if expected_path else None):
        raise AssertionError(f"路径跳数不正确：{report!r}")
    _assert_report_edges(report, scanned_modules)
    if str(project) in result.stdout or str(temporary_root) in result.stdout:
        raise AssertionError("CLI 输出泄露了临时项目的绝对路径")
    return report


def main() -> int:
    temporary_base = Path(os.environ.get("TMPDIR", tempfile.gettempdir())).resolve()
    temporary_base.mkdir(parents=True, exist_ok=True)
    evidence_path = temporary_base / "module_dependency_path_smoke.json"
    try:
        with tempfile.TemporaryDirectory(
            prefix="atlas-module-dependency-path-", dir=temporary_base
        ) as temporary:
            temporary_root = Path(temporary)
            wheelhouse = temporary_root / "wheelhouse"
            wheelhouse.mkdir()
            environment = os.environ.copy()
            environment["TMPDIR"] = str(temporary_root)
            environment["PIP_CACHE_DIR"] = str(temporary_root / "pip-cache")
            environment["UV_CACHE_DIR"] = str(temporary_root / "uv-cache")
            environment["PYTHONDONTWRITEBYTECODE"] = "1"
            environment.pop("PYTHONPATH", None)
            environment.pop("PYTHONHOME", None)

            uv = shutil.which("uv")
            if uv is None:
                raise RuntimeError("构建隔离安装包需要 uv，请先安装 uv。")
            _run(
                [uv, "build", "--wheel", "--out-dir", str(wheelhouse)],
                cwd=REPOSITORY,
                environment=environment,
                temporary_root=temporary_root,
            )
            wheels = list(wheelhouse.glob("*.whl"))
            if len(wheels) != 1:
                raise AssertionError(f"预期生成一个 wheel，实际为：{wheels!r}")

            venv = temporary_root / "venv"
            _run(
                [sys.executable, "-m", "venv", str(venv)],
                cwd=temporary_root,
                environment=environment,
                temporary_root=temporary_root,
            )
            scripts_directory = "Scripts" if os.name == "nt" else "bin"
            executable_name = "atlas.exe" if os.name == "nt" else "atlas"
            executable = venv / scripts_directory / executable_name
            python = (
                venv
                / scripts_directory
                / ("python.exe" if os.name == "nt" else "python")
            )
            _run(
                [
                    str(python),
                    "-m",
                    "pip",
                    "install",
                    "--disable-pip-version-check",
                    str(wheels[0]),
                ],
                cwd=temporary_root,
                environment=environment,
                temporary_root=temporary_root,
            )

            outside = temporary_root / "outside-repository"
            outside.mkdir()
            help_result = _run(
                [str(executable), "--help"],
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
            )
            if (
                "module-route" not in help_result.stdout
                or "静态依赖路径" not in help_result.stdout
            ):
                raise AssertionError(
                    f"正式 CLI 帮助缺少中文命令说明：{help_result.stdout}"
                )
            route_help = _run(
                [str(executable), "module-route", "--help"],
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
            )
            if "起始模块 ID 或项目相对路径" not in route_help.stdout:
                raise AssertionError(
                    f"路径查询帮助缺少中文参数说明：{route_help.stdout}"
                )

            project = temporary_root / "project"
            project.mkdir()
            _write_project(project)
            index_path = temporary_root / "index"
            _run(
                [str(executable), "scan", str(project), "--out", str(index_path)],
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
            )
            index_file = index_path / "index.json"
            index = json.loads(index_file.read_text(encoding="utf-8"))
            scanned_modules = {module["id"]: module for module in index["modules"]}

            direct = _query(
                executable,
                project,
                "shop.app",
                "shop.catalog",
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
                scanned_modules=scanned_modules,
                expected_path=["shop.app", "shop.catalog"],
                expected_relationship="direct_dependency",
            )
            indirect = _query(
                executable,
                project,
                "shop.checkout",
                "shop.catalog",
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
                scanned_modules=scanned_modules,
                expected_path=["shop.checkout", "shop.service", "shop.catalog"],
                expected_relationship="indirect_dependency",
            )
            unreachable = _query(
                executable,
                project,
                "shop.catalog",
                "shop.checkout",
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
                scanned_modules=scanned_modules,
                expected_path=[],
                expected_relationship="no_path",
            )
            cycle = _query(
                executable,
                project,
                "shop.cycle_a",
                "shop.catalog",
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
                scanned_modules=scanned_modules,
                expected_path=["shop.cycle_a", "shop.cycle_b", "shop.catalog"],
                expected_relationship="indirect_dependency",
            )
            reverse_cycle = _query(
                executable,
                project,
                "shop.cycle_b",
                "shop.cycle_a",
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
                scanned_modules=scanned_modules,
                expected_path=["shop.cycle_b", "shop.cycle_a"],
                expected_relationship="direct_dependency",
            )

            text_result = _run(
                [
                    str(executable),
                    "module-route",
                    str(project),
                    "shop.checkout",
                    "shop.catalog",
                ],
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
            )
            for expected in (
                "关系类型：间接依赖",
                "总跳数：2",
                "shop.checkout → shop.service → shop.catalog",
            ):
                if expected not in text_result.stdout:
                    raise AssertionError(
                        f"文本结果缺少 {expected!r}：{text_result.stdout}"
                    )
            if (
                str(project) in text_result.stdout
                or str(temporary_root) in text_result.stdout
            ):
                raise AssertionError("CLI 文本输出泄露了临时项目的绝对路径")

            unreachable_text = _run(
                [
                    str(executable),
                    "module-route",
                    str(project),
                    "shop.catalog",
                    "shop.checkout",
                ],
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
            )
            for expected in (
                "关系类型：无路径",
                "总跳数：无路径",
                "无路径：未找到从 shop.catalog 到 shop.checkout",
            ):
                if expected not in unreachable_text.stdout:
                    raise AssertionError(
                        f"无路径文本结果缺少 {expected!r}：{unreachable_text.stdout}"
                    )
            if (
                str(project) in unreachable_text.stdout
                or str(temporary_root) in unreachable_text.stdout
            ):
                raise AssertionError("无路径文本输出泄露了临时项目的绝对路径")

            outcome = {
                "status": "passed",
                "verified": {
                    "direct": direct["path"],
                    "indirect": indirect["path"],
                    "unreachable": unreachable["relationship"],
                    "cycle": cycle["path"],
                    "reverse_cycle": reverse_cycle["path"],
                    "text_output": text_result.stdout,
                    "unreachable_text": unreachable_text.stdout,
                },
                "commands": RECORDS,
            }
    except Exception as error:
        outcome = {
            "status": "failed",
            "error": _sanitize(str(error), temporary_root)
            if "temporary_root" in locals()
            else str(error),
            "commands": RECORDS,
        }
        raise
    finally:
        evidence_path.write_text(
            json.dumps(outcome, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    print("已通过隔离安装的正式 CLI 验证直接、间接、不可达和循环依赖路径。")
    print("命令、退出码及脱敏输出已保存至：$TMPDIR/module_dependency_path_smoke.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
