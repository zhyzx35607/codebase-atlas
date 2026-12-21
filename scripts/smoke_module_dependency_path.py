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
    sanitized = value.replace(str(REPOSITORY), "<REPOSITORY>").replace(
        str(temporary_root), "<TMPDIR>"
    )
    return sanitized.replace(str(Path.home()), "<HOME>")


def _run(
    command: list[str],
    *,
    cwd: Path,
    environment: dict[str, str],
    temporary_root: Path,
) -> subprocess.CompletedProcess[str]:
    command_text = shlex.join(command)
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
            "command": _sanitize(command_text, temporary_root),
            "cwd": _sanitize(str(cwd), temporary_root),
            "exit_code": result.returncode,
            "stdout": _sanitize(result.stdout, temporary_root),
            "stderr": _sanitize(result.stderr, temporary_root),
        }
    )
    print(f"命令：{_sanitize(command_text, temporary_root)}")
    print(f"退出码：{result.returncode}")
    if result.stdout:
        print(f"标准输出：\n{_sanitize(result.stdout, temporary_root).rstrip()}")
    if result.stderr:
        print(f"标准错误：\n{_sanitize(result.stderr, temporary_root).rstrip()}")
    if result.returncode:
        raise RuntimeError(
            f"命令失败（{result.returncode}）："
            f"{_sanitize(command_text, temporary_root)}\n"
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
        "buyer.py": "from .checkout import get_checkout_price\n",
        "catalog.py": "PRICE = 12\n",
        "checkout.py": (
            "from .service import get_price\n"
            "from .catalog import PRICE\n"
            "\n"
            "def get_checkout_price():\n"
            "    return get_price() + PRICE\n"
        ),
        "service.py": "from .catalog import PRICE\n\ndef get_price():\n    return PRICE\n",
        "cycle_a.py": "from .cycle_b import relay\n",
        "cycle_b.py": "from .cycle_a import relay\nfrom .catalog import PRICE\n",
    }
    for filename, contents in modules.items():
        (package / filename).write_text(contents, encoding="utf-8")


def _snapshot_sources(project: Path) -> dict[str, bytes]:
    return {
        source.relative_to(project).as_posix(): source.read_bytes()
        for source in sorted(project.rglob("*.py"))
    }


def _assert_report_edges(
    report: dict[str, Any],
    scanned_modules: dict[str, dict[str, Any]],
    source_snapshot: dict[str, bytes],
) -> None:
    path = report.get("path")
    edges = report.get("edges")
    if not isinstance(path, list) or not isinstance(edges, list):
        raise TypeError(f"路径报告结构无效：{report!r}")
    if len(edges) != max(0, len(path) - 1):
        raise AssertionError(f"路径跳数与边数量不一致：{report!r}")

    for (source, target), edge in zip(pairwise(path), edges, strict=True):
        if (edge.get("source"), edge.get("target")) != (source, target):
            raise AssertionError(f"路径边顺序不一致：{edge!r}")
        module = scanned_modules.get(source)
        if module is None:
            raise AssertionError(f"起点模块不在正式扫描索引中：{source}")
        source_path = module.get("path")
        if edge.get("path") != source_path:
            raise AssertionError(f"路径边文件不匹配扫描索引：{edge!r}")
        imports = module.get("imports", [])
        references = edge.get("references")
        if not isinstance(references, list) or not references:
            raise AssertionError(f"路径边缺少导入引用：{edge!r}")

        for reference in references:
            line_number = reference.get("line")
            reference_path = reference.get("path")
            statement = reference.get("statement")
            if reference_path != source_path:
                raise AssertionError(f"导入引用路径不匹配模块源码：{reference!r}")
            if not isinstance(line_number, int) or line_number < 1:
                raise AssertionError(f"导入引用缺少有效行号：{reference!r}")
            if not isinstance(statement, str) or not statement:
                raise AssertionError(f"导入引用缺少源码语句：{reference!r}")
            source_contents = source_snapshot.get(reference_path)
            if source_contents is None:
                raise AssertionError(f"导入引用文件不在源码快照中：{reference_path}")
            source_lines = source_contents.decode("utf-8").splitlines()
            if line_number > len(source_lines):
                raise AssertionError(f"导入引用行号超出源码范围：{reference!r}")
            if source_lines[line_number - 1].strip() != statement:
                raise AssertionError(
                    f"导入引用不是指定源码行：{reference!r}；"
                    f"实际源码：{source_lines[line_number - 1].strip()!r}"
                )
            if not any(
                imported.get("resolved")
                and imported.get("target") == target
                and imported.get("line") == line_number
                for imported in imports
            ):
                raise AssertionError(
                    f"路径引用不是扫描索引中的有向导入："
                    f"{source} → {target}，第 {line_number} 行"
                )

        first_reference = references[0]
        if edge.get("line") != first_reference.get("line") or edge.get(
            "statement"
        ) != first_reference.get("statement"):
            raise AssertionError(f"路径边摘要与引用不一致：{edge!r}")


def _query(
    executable: str,
    project: Path,
    source: str,
    target: str,
    *,
    cwd: Path,
    environment: dict[str, str],
    temporary_root: Path,
    scanned_modules: dict[str, dict[str, Any]],
    source_snapshot: dict[str, bytes],
    expected_path: list[str],
    expected_relationship: str,
) -> dict[str, Any]:
    result = _run(
        [
            executable,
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
    expected_hops = len(expected_path) - 1 if expected_path else None
    if report.get("hops") != expected_hops:
        raise AssertionError(f"路径跳数不正确：{report!r}")
    _assert_report_edges(report, scanned_modules, source_snapshot)
    if str(project) in result.stdout or str(temporary_root) in result.stdout:
        raise AssertionError("CLI JSON 输出泄露了临时项目的绝对路径")
    return report


def _assert_no_absolute_paths(
    output: str, project: Path, temporary_root: Path, label: str
) -> None:
    if str(project) in output or str(temporary_root) in output:
        raise AssertionError(f"{label}输出泄露了临时项目的绝对路径")


def main() -> int:
    temporary_base = Path(os.environ.get("TMPDIR", tempfile.gettempdir())).resolve()
    if temporary_base.is_relative_to(REPOSITORY):
        temporary_base = Path(tempfile.gettempdir()).resolve()
    if temporary_base.is_relative_to(REPOSITORY):
        raise RuntimeError(f"TMPDIR 必须位于源码仓库外：{temporary_base}")
    temporary_base.mkdir(parents=True, exist_ok=True)
    evidence_path = temporary_base / "module_dependency_path_smoke.json"
    try:
        with tempfile.TemporaryDirectory(
            prefix="atlas-module-dependency-path-", dir=temporary_base
        ) as temporary:
            temporary_root = Path(temporary).resolve()
            wheelhouse = temporary_root / "wheelhouse"
            wheelhouse.mkdir()
            environment = os.environ.copy()
            environment["TMPDIR"] = str(temporary_root)
            environment["PIP_CACHE_DIR"] = str(temporary_root / "pip-cache")
            environment["PYTHONDONTWRITEBYTECODE"] = "1"
            environment.pop("PYTHONPATH", None)
            environment.pop("PYTHONHOME", None)

            uv = shutil.which("uv")
            if uv is None:
                raise RuntimeError("构建隔离安装包需要 uv，请先安装 uv。")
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
                cwd=REPOSITORY,
                environment=environment,
                temporary_root=temporary_root,
            )
            wheels = sorted(wheelhouse.glob("*.whl"))
            if len(wheels) != 1:
                raise AssertionError(f"预期生成一个 wheel，实际找到：{wheels!r}")

            venv = temporary_root / "venv"
            _run(
                [sys.executable, "-m", "venv", str(venv)],
                cwd=temporary_root,
                environment=environment,
                temporary_root=temporary_root,
            )
            scripts_directory = "Scripts" if os.name == "nt" else "bin"
            executable_name = "atlas.exe" if os.name == "nt" else "atlas"
            python_name = "python.exe" if os.name == "nt" else "python"
            scripts = venv / scripts_directory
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
                cwd=temporary_root,
                environment=environment,
                temporary_root=temporary_root,
            )
            if not atlas.is_file():
                raise AssertionError(f"安装后没有生成 Atlas CLI：{atlas}")
            atlas_executable = str(atlas)

            outside = temporary_root / "outside-repository"
            outside.mkdir()
            help_result = _run(
                [atlas_executable, "--help"],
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
                [atlas_executable, "module-route", "--help"],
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
                [atlas_executable, "scan", str(project), "--out", str(index_path)],
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
            )
            index_file = index_path / "index.json"
            index = json.loads(index_file.read_text(encoding="utf-8"))
            scanned_modules = {module["id"]: module for module in index["modules"]}
            source_snapshot_before = _snapshot_sources(project)

            direct = _query(
                atlas_executable,
                project,
                "shop.checkout",
                "shop.catalog",
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
                scanned_modules=scanned_modules,
                source_snapshot=source_snapshot_before,
                expected_path=["shop.checkout", "shop.catalog"],
                expected_relationship="direct_dependency",
            )
            indirect = _query(
                atlas_executable,
                project,
                "shop.buyer",
                "shop.catalog",
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
                scanned_modules=scanned_modules,
                source_snapshot=source_snapshot_before,
                expected_path=["shop.buyer", "shop.checkout", "shop.catalog"],
                expected_relationship="indirect_dependency",
            )
            unreachable = _query(
                atlas_executable,
                project,
                "shop.catalog",
                "shop.buyer",
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
                scanned_modules=scanned_modules,
                source_snapshot=source_snapshot_before,
                expected_path=[],
                expected_relationship="no_path",
            )
            cycle = _query(
                atlas_executable,
                project,
                "shop.cycle_a",
                "shop.catalog",
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
                scanned_modules=scanned_modules,
                source_snapshot=source_snapshot_before,
                expected_path=["shop.cycle_a", "shop.cycle_b", "shop.catalog"],
                expected_relationship="indirect_dependency",
            )
            reverse_cycle = _query(
                atlas_executable,
                project,
                "shop.cycle_b",
                "shop.cycle_a",
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
                scanned_modules=scanned_modules,
                source_snapshot=source_snapshot_before,
                expected_path=["shop.cycle_b", "shop.cycle_a"],
                expected_relationship="direct_dependency",
            )

            text_result = _run(
                [
                    atlas_executable,
                    "module-route",
                    str(project),
                    "shop.buyer",
                    "shop.catalog",
                ],
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
            )
            for expected in (
                "关系类型：间接依赖",
                "总跳数：2",
                "shop.buyer → shop.checkout → shop.catalog",
                "shop/buyer.py:1",
                "shop/checkout.py:2",
            ):
                if expected not in text_result.stdout:
                    raise AssertionError(f"文本结果缺少 {expected!r}")
            _assert_no_absolute_paths(
                text_result.stdout, project, temporary_root, "CLI 文本"
            )

            unreachable_text = _run(
                [
                    atlas_executable,
                    "module-route",
                    str(project),
                    "shop.catalog",
                    "shop.buyer",
                ],
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
            )
            for expected in (
                "关系类型：无路径",
                "总跳数：无路径",
                "无路径：当前已分析范围内未找到从 shop.catalog 到 shop.buyer",
            ):
                if expected not in unreachable_text.stdout:
                    raise AssertionError(f"无路径文本结果缺少 {expected!r}")
            _assert_no_absolute_paths(
                unreachable_text.stdout, project, temporary_root, "无路径文本"
            )

            markdown_result = _run(
                [
                    atlas_executable,
                    "module-route",
                    str(project),
                    "shop.buyer",
                    "shop.catalog",
                    "--format",
                    "markdown",
                ],
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
            )
            for expected in (
                "# 模块依赖路径阅读清单",
                "- 关系类型：间接依赖",
                "`shop.buyer` → `shop.checkout`",
                "`shop/buyer.py:1`",
                "`shop/checkout.py:2`",
            ):
                if expected not in markdown_result.stdout:
                    raise AssertionError(f"Markdown 终端输出缺少 {expected!r}")
            _assert_no_absolute_paths(
                markdown_result.stdout, project, temporary_root, "Markdown 终端"
            )

            markdown_file = temporary_root / "route.md"
            markdown_file_result = _run(
                [
                    atlas_executable,
                    "module-route",
                    str(project),
                    "shop.buyer",
                    "shop.catalog",
                    "--format",
                    "markdown",
                    "--out",
                    str(markdown_file),
                ],
                cwd=outside,
                environment=environment,
                temporary_root=temporary_root,
            )
            written_markdown = markdown_file.read_text(encoding="utf-8")
            if written_markdown != markdown_result.stdout:
                raise AssertionError("Markdown --out 文件与 Markdown 终端内容不一致")
            if "已写入模块依赖路径：" not in markdown_file_result.stdout:
                raise AssertionError("Markdown --out 命令未报告文件写入结果")
            _assert_no_absolute_paths(
                written_markdown, project, temporary_root, "Markdown 文件"
            )

            source_snapshot_after = _snapshot_sources(project)
            if source_snapshot_after != source_snapshot_before:
                changed_paths = sorted(
                    path
                    for path in source_snapshot_before.keys()
                    | source_snapshot_after.keys()
                    if source_snapshot_before.get(path)
                    != source_snapshot_after.get(path)
                )
                raise AssertionError(f"查询前后源码快照发生变化：{changed_paths!r}")

            verified = {
                "direct_route": direct["path"],
                "shortest_route_over_longer_alternative": indirect["path"],
                "unreachable_relationship": unreachable["relationship"],
                "cycle_route": cycle["path"],
                "reverse_cycle_route": reverse_cycle["path"],
                "text_route": indirect["path"],
                "markdown_stdout_file_equal": True,
                "source_snapshot_unchanged": True,
                "source_files_checked": len(source_snapshot_before),
            }
            outcome = {
                "status": "passed",
                "verified": verified,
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

    print("查询结果：")
    print(json.dumps(verified, ensure_ascii=False, indent=2))
    print("Markdown 核验：终端输出与 --out 文件逐字一致。")
    print(
        f"源码快照核验：前后完全一致，共 {verified['source_files_checked']} 个 Python 文件。"
    )
    print(
        "所有命令、退出码及脱敏输出已保存至：$TMPDIR/module_dependency_path_smoke.json"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
