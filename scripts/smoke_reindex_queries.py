"""通过已安装 wheel 冒烟检查增量索引后的查询结果。"""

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
MOVED_OLD_PATH = Path("source_zone/moved_module.py")
MOVED_NEW_PATH = Path("destination_zone/relocated_module.py")
UNCHANGED_CONSUMER = Path("unchanged_consumer.py")
RENAME_OLD_PATH = Path("rename_source.py")
RENAME_NEW_PATH = Path("rename_destination.py")
DELETED_PATH = Path("deletion_module.py")


def _environment(cache: Path) -> dict[str, str]:
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    environment.pop("PYTHONHOME", None)
    environment["UV_CACHE_DIR"] = str(cache)
    environment["UV_OFFLINE"] = "1"
    return environment


class Runner:
    def __init__(self, workspace: Path, cache: Path) -> None:
        self.environment = _environment(cache)
        self.log_path = workspace / "logs" / "commands.log"
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def run(
        self,
        command: list[str],
        *,
        cwd: Path,
        timeout: int = 60,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            command,
            cwd=cwd,
            env=self.environment,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        with self.log_path.open("a", encoding="utf-8") as log:
            log.write(f"$ {' '.join(command)}\n")
            log.write(f"exit={result.returncode}\n")
            if result.stdout:
                log.write(f"stdout:\n{result.stdout}")
            if result.stderr:
                log.write(f"stderr:\n{result.stderr}")
            log.write("\n")
        if check and result.returncode:
            rendered = " ".join(command)
            raise RuntimeError(
                f"命令失败（{result.returncode}）：{rendered}\n"
                f"stdout:\n{result.stdout}\n"
                f"stderr:\n{result.stderr}"
            )
        return result


def _write_fixture(project: Path) -> None:
    (project / MOVED_OLD_PATH).parent.mkdir(parents=True)
    (project / MOVED_OLD_PATH).write_text(
        "def moved_target(value):\n"
        "    return value + 1\n"
        "\n"
        "def local_moved_caller(value):\n"
        "    return moved_target(value)\n",
        encoding="utf-8",
    )
    (project / UNCHANGED_CONSUMER).write_text(
        "from source_zone.moved_module import moved_target\n"
        "\n"
        "def unchanged_consumer(value):\n"
        "    return moved_target(value)\n",
        encoding="utf-8",
    )
    (project / RENAME_OLD_PATH).write_text(
        "def rename_target(value):\n    return value + 10\n",
        encoding="utf-8",
    )
    (project / DELETED_PATH).write_text(
        "def deleted_target(value):\n    return value\n",
        encoding="utf-8",
    )


def _assert_search(
    result: subprocess.CompletedProcess[str],
    *,
    name: str,
    path: str,
    line: int,
    source: str,
) -> None:
    output = result.stdout
    location = f"{path}:{line}"
    if name not in output or location not in output or source not in output:
        raise AssertionError(
            f"搜索没有定位到 {name} {location} 或源码片段 {source!r}：\n{output}"
        )


def _assert_only_search_path(output: str, *, included: str, excluded: str) -> None:
    if included not in output:
        raise AssertionError(f"搜索结果缺少新路径 {included!r}：\n{output}")
    if excluded in output:
        raise AssertionError(f"搜索结果仍包含旧路径 {excluded!r}：\n{output}")


def _read_index(atlas: Path) -> dict[str, Any]:
    return json.loads((atlas / "index.json").read_text(encoding="utf-8"))


def _assert_changed_files(atlas: Path) -> None:
    index = _read_index(atlas)
    details = index.get("incremental", {}).get("changed_file_details", [])
    statuses = {item.get("path"): item.get("status") for item in details}
    expected = {
        MOVED_OLD_PATH.as_posix(): "deleted",
        MOVED_NEW_PATH.as_posix(): "added",
        RENAME_OLD_PATH.as_posix(): "deleted",
        RENAME_NEW_PATH.as_posix(): "added",
        DELETED_PATH.as_posix(): "deleted",
    }
    for path, status in expected.items():
        if statuses.get(path) != status:
            raise AssertionError(f"增量摘要没有报告 {path} 为 {status}：{details!r}")


def _report_json(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise AssertionError(
            f"symbol-calls --format json 输出无效：{result.stdout}"
        ) from error
    if not isinstance(report, dict):
        raise TypeError(f"symbol-calls 报告不是对象：{report!r}")
    return report


def _assert_call_edge(
    report: dict[str, Any],
    *,
    target_path: str,
    target_line: int,
    caller_name: str,
    caller_path: str,
    caller_line: int,
    call_path: str,
    call_line: int,
) -> None:
    symbol = report.get("symbol", {})
    if symbol.get("path") != target_path or symbol.get("line") != target_line:
        raise AssertionError(f"调用报告目标位置不正确：{report!r}")
    edge = next(
        (
            item
            for item in report.get("callers", [])
            if item.get("caller", {}).get("qualname") == caller_name
        ),
        None,
    )
    if edge is None:
        raise AssertionError(f"调用报告没有找到 {caller_name}：{report!r}")
    caller = edge["caller"]
    if caller.get("path") != caller_path or caller.get("line") != caller_line:
        raise AssertionError(f"调用者定义位置不正确：{edge!r}")
    if edge.get("path") != call_path or edge.get("line") != call_line:
        raise AssertionError(f"调用点位置不正确：{edge!r}")


def _assert_unresolved_consumer(report: dict[str, Any]) -> None:
    if report.get("callees"):
        raise AssertionError(f"旧导入不应继续作为静态调用边：{report!r}")
    item = next(
        (
            item
            for item in report.get("unresolved", [])
            if item.get("path") == UNCHANGED_CONSUMER.as_posix()
        ),
        None,
    )
    expected_line = 4
    if item is None:
        raise AssertionError(f"没有报告 unchanged_consumer 的未解析调用：{report!r}")
    if item.get("line") != expected_line or "moved_target(value)" not in item.get(
        "source", ""
    ):
        raise AssertionError(f"未解析调用的位置或源码不正确：{item!r}")


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    temporary_root.mkdir(parents=True, exist_ok=True)
    uv = shutil.which("uv")
    if uv is None:
        raise RuntimeError("未找到 uv，无法构建离线 wheel")

    persisted_log = os.environ.get("ATLAS_REINDEX_SMOKE_LOG")
    log_source: Path | None = None

    cache = Path(os.environ.get("UV_CACHE_DIR", "/data/goal-cache/uv"))
    if not cache.is_dir():
        cache = temporary_root / "atlas-reindex-uv-cache"

    try:
        with tempfile.TemporaryDirectory(
            prefix="atlas-reindex-queries-", dir=temporary_root
        ) as temporary:
            workspace = Path(temporary)
            project = workspace / "project"
            project.mkdir()
            atlas = workspace / "atlas"
            wheel_dir = workspace / "wheel"
            venv = workspace / "venv"
            wheel_dir.mkdir()
            _write_fixture(project)

            runner = Runner(workspace, cache)
            log_source = runner.log_path
            runner.run(
            [uv, "build", "--wheel", "--out-dir", str(wheel_dir)],
            cwd=REPOSITORY,
            timeout=120,
            )
            wheels = sorted(wheel_dir.glob("*.whl"))
            if len(wheels) != 1:
                raise AssertionError(f"没有得到唯一 wheel：{wheels!r}")
            runner.run(
            [
                uv,
                "venv",
                "--no-project",
                "--python",
                sys.executable,
                str(venv),
            ],
            cwd=workspace,
            timeout=60,
            )
            venv_python = venv / (
                "Scripts/python.exe" if os.name == "nt" else "bin/python"
            )
            cli = venv / (
                "Scripts/codebase-atlas.exe"
                if os.name == "nt"
                else "bin/codebase-atlas"
            )
            runner.run(
            [
                uv,
                "pip",
                "install",
                "--python",
                str(venv_python),
                "--no-index",
                "--no-deps",
                str(wheels[0]),
            ],
            cwd=workspace,
            timeout=60,
            )
            if not cli.is_file():
                raise AssertionError(f"wheel 安装后没有生成 CLI：{cli}")
            command = [str(cli)]

        runner.run(command + ["scan", str(project), "--out", str(atlas)], cwd=project)
        _assert_search(
            runner.run(
                command
                + [
                    "search",
                    "moved_target",
                    "--atlas",
                    str(atlas),
                    "--kind",
                    "function",
                ],
                cwd=project,
            ),
            name="moved_target",
            path=MOVED_OLD_PATH.as_posix(),
            line=1,
            source="def moved_target(value):",
        )
        _assert_search(
            runner.run(
                command
                + [
                    "search",
                    "rename_target",
                    "--atlas",
                    str(atlas),
                    "--kind",
                    "function",
                ],
                cwd=project,
            ),
            name="rename_target",
            path=RENAME_OLD_PATH.as_posix(),
            line=1,
            source="def rename_target(value):",
        )
        _assert_search(
            runner.run(
                command
                + [
                    "search",
                    "deleted_target",
                    "--atlas",
                    str(atlas),
                    "--kind",
                    "function",
                ],
                cwd=project,
            ),
            name="deleted_target",
            path=DELETED_PATH.as_posix(),
            line=1,
            source="def deleted_target(value):",
        )

        baseline_callers = runner.run(
            command
            + [
                "callers",
                str(project),
                "--atlas",
                str(atlas),
                "--symbol",
                "source_zone.moved_module.moved_target",
                "--depth",
                "1",
            ],
            cwd=project,
        )
        if (
            "local_moved_caller" not in baseline_callers.stdout
            or "unchanged_consumer" not in baseline_callers.stdout
        ):
            raise AssertionError(
                f"初始 callers 没有包含两个调用者：\n{baseline_callers.stdout}"
            )
        baseline_calls = _report_json(
            runner.run(
                command
                + [
                    "symbol-calls",
                    str(project),
                    "--atlas",
                    str(atlas),
                    "--symbol",
                    "source_zone.moved_module.moved_target",
                    "--direction",
                    "incoming",
                    "--format",
                    "json",
                ],
                cwd=project,
            )
        )
        if len(baseline_calls.get("callers", [])) != 2:
            raise AssertionError(
                f"初始 symbol-calls 调用者数量不正确：{baseline_calls!r}"
            )

        (project / MOVED_NEW_PATH).parent.mkdir(parents=True)
        (project / MOVED_OLD_PATH).rename(project / MOVED_NEW_PATH)
        (project / MOVED_NEW_PATH).write_text(
            "# relocated module\n"
            "\n"
            "\n"
            "def moved_target(value):\n"
            "    return value + 2\n"
            "\n"
            "def local_moved_caller(value):\n"
            "    return moved_target(value)\n",
            encoding="utf-8",
        )
        (project / RENAME_OLD_PATH).rename(project / RENAME_NEW_PATH)
        (project / DELETED_PATH).unlink()

        runner.run(
            command + ["incremental-index", str(project), "--atlas", str(atlas)],
            cwd=project,
        )
        _assert_changed_files(atlas)

        _assert_search(
            runner.run(
                command
                + [
                    "search",
                    "moved_target",
                    "--atlas",
                    str(atlas),
                    "--kind",
                    "function",
                ],
                cwd=project,
            ),
            name="moved_target",
            path=MOVED_NEW_PATH.as_posix(),
            line=4,
            source="def moved_target(value):",
        )
        moved_search = runner.run(
            command
            + [
                "search",
                "moved_target",
                "--atlas",
                str(atlas),
                "--kind",
                "function",
            ],
            cwd=project,
        )
        _assert_only_search_path(
            moved_search.stdout,
            included=MOVED_NEW_PATH.as_posix(),
            excluded=MOVED_OLD_PATH.as_posix(),
        )
        rename_search = runner.run(
            command
            + [
                "search",
                "rename_target",
                "--atlas",
                str(atlas),
                "--kind",
                "function",
            ],
            cwd=project,
        )
        _assert_only_search_path(
            rename_search.stdout,
            included=RENAME_NEW_PATH.as_posix(),
            excluded=RENAME_OLD_PATH.as_posix(),
        )
        for query in ("deleted_target", "source_zone/moved_module.py"):
            no_match = runner.run(
                command + ["search", query, "--atlas", str(atlas)],
                cwd=project,
            )
            if "没有找到" not in no_match.stdout:
                raise AssertionError(
                    f"搜索 {query!r} 仍然返回旧结果：\n{no_match.stdout}"
                )

        calls = _report_json(
            runner.run(
                command
                + [
                    "symbol-calls",
                    str(project),
                    "--atlas",
                    str(atlas),
                    "--symbol",
                    "destination_zone.relocated_module.moved_target",
                    "--direction",
                    "incoming",
                    "--format",
                    "json",
                ],
                cwd=project,
            )
        )
        _assert_call_edge(
            calls,
            target_path=MOVED_NEW_PATH.as_posix(),
            target_line=4,
            caller_name="local_moved_caller",
            caller_path=MOVED_NEW_PATH.as_posix(),
            caller_line=7,
            call_path=MOVED_NEW_PATH.as_posix(),
            call_line=8,
        )
        if any(
            item.get("path") == UNCHANGED_CONSUMER.as_posix()
            for item in calls.get("callers", [])
        ):
            raise AssertionError(f"旧导入仍被列为静态调用者：{calls!r}")

        callers = runner.run(
            command
            + [
                "callers",
                str(project),
                "--atlas",
                str(atlas),
                "--symbol",
                "destination_zone.relocated_module.moved_target",
                "--depth",
                "1",
            ],
            cwd=project,
        )
        if (
            f"目标位置：{MOVED_NEW_PATH.as_posix()}:4" not in callers.stdout
            or f"调用位置：{MOVED_NEW_PATH.as_posix()}:8" not in callers.stdout
            or "unchanged_consumer" in callers.stdout
        ):
            raise AssertionError(
                f"增量 callers 位置或旧调用者不正确：\n{callers.stdout}"
            )

        unresolved = _report_json(
            runner.run(
                command
                + [
                    "symbol-calls",
                    str(project),
                    "--atlas",
                    str(atlas),
                    "--symbol",
                    "unchanged_consumer.unchanged_consumer",
                    "--direction",
                    "outgoing",
                    "--format",
                    "json",
                ],
                cwd=project,
            )
        )
        _assert_unresolved_consumer(unresolved)

        for old_symbol in (
            "source_zone.moved_module.moved_target",
            "deletion_module.deleted_target",
        ):
            rejected = runner.run(
                command
                + [
                    "symbol-calls",
                    str(project),
                    "--atlas",
                    str(atlas),
                    "--symbol",
                    old_symbol,
                    "--format",
                    "json",
                ],
                cwd=project,
                check=False,
            )
            if rejected.returncode == 0:
                raise AssertionError(f"旧符号 {old_symbol} 不应继续可查询")

        print(
            "增量查询恢复冒烟通过：已安装 wheel 的 search、callers 和 symbol-calls 均读取更新后的索引。"
        )
    finally:
        if persisted_log and log_source and log_source.is_file():
            destination = Path(persisted_log)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(log_source, destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
