"""通过真实 CLI 检查增量索引的新增、修改、删除和查询刷新。"""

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
    """Resolve an installed official CLI, with the source-tree module as fallback."""

    for executable in ("codebase-atlas", "atlas"):
        path = shutil.which(executable)
        if path:
            return [path]
    return [sys.executable, "-m", "codebase_atlas"]


def _environment() -> dict[str, str]:
    environment = os.environ.copy()
    source = str(REPOSITORY / "src")
    current = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = os.pathsep.join(
        item for item in (source, current) if item
    )
    return environment


def _run(command: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=cwd,
        env=_environment(),
        check=False,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode:
        rendered = " ".join(command)
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{rendered}\n"
            f"stdout:\n{result.stdout}\n"
            f"stderr:\n{result.stderr}"
        )
    return result


def _git(project: Path, *arguments: str) -> None:
    _run(["git", *arguments], cwd=project)


def _write_fixture(project: Path) -> None:
    (project / ".gitignore").write_text(".atlas/\n", encoding="utf-8")
    source = project / "src"
    source.mkdir()
    (source / "app.py").write_text(
        "def helper(value):\n    return value + 1\n",
        encoding="utf-8",
    )
    (source / "caller.py").write_text(
        "from app import helper\n\ndef call_helper(value):\n    return helper(value)\n",
        encoding="utf-8",
    )
    (source / "legacy.py").write_text(
        'def removed_legacy_entry():\n    return "old"\n', encoding="utf-8"
    )
    (project / "outside.py").write_text(
        "def outside_helper():\n    return 'before'\n", encoding="utf-8"
    )
    (project / "outside_deleted.py").write_text(
        "def outside_obsolete():\n    return 'kept until full refresh'\n",
        encoding="utf-8",
    )


def _initialise_git(project: Path) -> None:
    _git(project, "init", "-q")
    _git(project, "config", "user.email", "atlas-smoke@example.invalid")
    _git(project, "config", "user.name", "Atlas smoke test")
    _git(
        project,
        "add",
        ".gitignore",
        "src/app.py",
        "src/caller.py",
        "src/legacy.py",
        "outside.py",
        "outside_deleted.py",
    )
    _git(project, "commit", "-qm", "initial fixture")


def _read_index(atlas: Path) -> dict[str, Any]:
    try:
        data = json.loads((atlas / "index.json").read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise AssertionError("Atlas index 不是有效 JSON") from error
    if not isinstance(data, dict):
        raise TypeError("Atlas index 顶层必须是 JSON 对象")
    return data


def _find_symbol(
    symbols: list[dict[str, Any]], *, path: str, qualname: str
) -> dict[str, Any] | None:
    return next(
        (
            symbol
            for symbol in symbols
            if symbol.get("path") == path and symbol.get("qualname") == qualname
        ),
        None,
    )


def _assert_initial_scan(atlas: Path) -> None:
    data = _read_index(atlas)
    modules = data.get("modules")
    symbols = data.get("symbols")
    if not isinstance(modules, list) or not isinstance(symbols, list):
        raise TypeError("scan 索引缺少 modules 或 symbols 列表")
    paths = {module.get("path") for module in modules if isinstance(module, dict)}
    expected_paths = {
        "src/app.py",
        "src/caller.py",
        "src/legacy.py",
        "outside.py",
        "outside_deleted.py",
    }
    if not expected_paths.issubset(paths):
        raise AssertionError(f"scan 未收录所有初始模块：{paths!r}")
    if _find_symbol(symbols, path="src/app.py", qualname="helper") is None:
        raise AssertionError("scan 未收录 src/app.py 中的 helper 符号")
    if (
        _find_symbol(symbols, path="src/legacy.py", qualname="removed_legacy_entry")
        is None
    ):
        raise AssertionError("scan 未收录 src/legacy.py 中的待删除符号")


def _apply_fixture_changes(project: Path) -> None:
    source = project / "src" / "app.py"
    source.write_text(
        source.read_text(encoding="utf-8").replace(
            "return value + 1", "return value + 2"
        ),
        encoding="utf-8",
    )
    (project / "src" / "fresh.py").write_text(
        "def freshly_added(item):\n    return f'fresh:{item}'\n",
        encoding="utf-8",
    )
    (project / "src" / "legacy.py").unlink()
    (project / "outside.py").write_text(
        "def outside_helper():\n    return 'after'\n", encoding="utf-8"
    )
    (project / "outside_deleted.py").unlink()
    (project / "outside_added.py").write_text(
        "def outside_added():\n    return 'not scanned yet'\n", encoding="utf-8"
    )


def _assert_incremental_refresh(atlas: Path) -> None:
    data = _read_index(atlas)
    modules = data.get("modules")
    symbols = data.get("symbols")
    if not isinstance(modules, list) or not isinstance(symbols, list):
        raise TypeError("增量索引缺少 modules 或 symbols 列表")

    paths = {module.get("path") for module in modules if isinstance(module, dict)}
    expected_paths = {
        "src/app.py",
        "src/caller.py",
        "src/fresh.py",
        "outside.py",
        "outside_deleted.py",
    }
    if paths != expected_paths:
        raise AssertionError(f"增量索引模块集合错误：{paths!r}")

    helper = _find_symbol(symbols, path="src/app.py", qualname="helper")
    if helper is None or "return value + 2" not in str(helper.get("source", "")):
        raise AssertionError("增量索引没有刷新 helper 的最新源码")
    if _find_symbol(symbols, path="src/fresh.py", qualname="freshly_added") is None:
        raise AssertionError("增量索引没有添加 freshly_added 符号")
    if (
        _find_symbol(symbols, path="src/legacy.py", qualname="removed_legacy_entry")
        is not None
    ):
        raise AssertionError("删除 legacy.py 后索引仍保留待删除符号")
    outside_helper = _find_symbol(symbols, path="outside.py", qualname="outside_helper")
    if outside_helper is None or "return 'before'" not in str(
        outside_helper.get("source", "")
    ):
        raise AssertionError("限定范围刷新时意外更新了范围外的文件")
    if (
        _find_symbol(symbols, path="outside_added.py", qualname="outside_added")
        is not None
    ):
        raise AssertionError("限定范围刷新时收录了范围外新增的符号")

    summary = data.get("incremental")
    if not isinstance(summary, dict):
        raise TypeError("索引缺少增量摘要")
    expected_statuses = {
        "src/app.py": "modified",
        "src/fresh.py": "added",
        "src/legacy.py": "deleted",
    }
    details = summary.get("changed_file_details")
    if not isinstance(details, list):
        raise TypeError("增量摘要缺少 changed_file_details")
    statuses = {
        item.get("path"): item.get("status")
        for item in details
        if isinstance(item, dict)
    }
    if statuses != expected_statuses:
        raise AssertionError(f"变化文件状态错误：{statuses!r}")

    if data.get("changed_file_details") != details:
        raise AssertionError("顶层 changed_file_details 与增量摘要不兼容")
    if data.get("changed_files") != summary.get("changed_files"):
        raise AssertionError("顶层 changed_files 与增量摘要不兼容")
    if summary.get("deleted_files") != ["src/legacy.py"]:
        raise AssertionError(f"删除文件摘要错误：{summary.get('deleted_files')!r}")


def _assert_incremental_json(
    result: subprocess.CompletedProcess[str], expected: dict[str, str]
) -> None:
    report = _parse_json_output(result, description="incremental-index --format json")
    if report.get("schema") != "codebase-atlas.incremental-index.v1":
        raise AssertionError(f"增量刷新 JSON schema 不兼容：{report!r}")
    data = report.get("data")
    if not isinstance(data, dict):
        raise TypeError(f"增量刷新 JSON 缺少 data 对象：{report!r}")
    statuses = {
        item.get("path"): item.get("status")
        for item in data.get("changed_file_details", [])
        if isinstance(item, dict)
    }
    if statuses != expected:
        raise AssertionError(f"增量刷新 JSON 文件状态错误：{statuses!r}")


def _assert_full_refresh(atlas: Path) -> None:
    data = _read_index(atlas)
    paths = {
        module.get("path")
        for module in data.get("modules", [])
        if isinstance(module, dict)
    }
    expected_paths = {
        "src/app.py",
        "src/caller.py",
        "src/fresh.py",
        "outside.py",
        "outside_added.py",
    }
    if paths != expected_paths:
        raise AssertionError(f"完整刷新后的模块集合错误：{paths!r}")
    symbols = data.get("symbols", [])
    if _find_symbol(symbols, path="outside.py", qualname="outside_helper") is None:
        raise AssertionError("完整刷新没有更新范围外的修改文件")
    if _find_symbol(symbols, path="outside_added.py", qualname="outside_added") is None:
        raise AssertionError("完整刷新没有收录范围外新增文件")
    if _find_symbol(symbols, path="outside_deleted.py", qualname="outside_obsolete"):
        raise AssertionError("完整刷新后仍保留范围外删除文件的符号")
    summary = data.get("incremental")
    if not isinstance(summary, dict) or summary.get("deleted_files") != [
        "outside_deleted.py"
    ]:
        raise AssertionError(f"完整刷新没有同步范围外删除：{summary!r}")


def _parse_json_output(
    result: subprocess.CompletedProcess[str], *, description: str
) -> dict[str, Any]:
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise AssertionError(
            f"{description} 未输出有效 JSON：{result.stdout!r}"
        ) from error
    if not isinstance(report, dict):
        raise TypeError(f"{description} JSON 顶层必须是对象：{report!r}")
    return report


def _assert_affected_json(result: subprocess.CompletedProcess[str]) -> None:
    report = _parse_json_output(result, description="affected --format json")
    changed = report.get("changed_files")
    if not isinstance(changed, list):
        raise TypeError(f"affected JSON 缺少 changed_files：{report!r}")
    statuses = {
        item.get("path"): item.get("status")
        for item in changed
        if isinstance(item, dict)
    }
    expected = {
        "src/app.py": "modified",
        "src/fresh.py": "added",
        "src/legacy.py": "deleted",
    }
    if statuses != expected:
        raise AssertionError(f"affected JSON 文件状态错误：{statuses!r}")

    symbols = report.get("symbols")
    if not isinstance(symbols, list):
        raise TypeError(f"affected JSON 缺少 symbols：{report!r}")
    names = {(symbol.get("path"), symbol.get("qualname")) for symbol in symbols}
    if ("src/app.py", "helper") not in names or (
        "src/fresh.py",
        "freshly_added",
    ) not in names:
        raise AssertionError(f"affected JSON 没有返回刷新后的符号：{names!r}")
    if any(path == "src/legacy.py" for path, _ in names):
        raise AssertionError("affected JSON 返回了已删除文件中的旧符号")


def _assert_search_json(
    result: subprocess.CompletedProcess[str],
    *,
    query: str,
    path: str,
    qualname: str,
    source_fragment: str,
) -> None:
    report = _parse_json_output(result, description="search --format json")
    if report.get("schema") != "codebase-atlas.symbol-search.v1":
        raise AssertionError(f"search JSON schema 不兼容：{report!r}")
    data = report.get("data")
    if not isinstance(data, dict) or data.get("query") != query:
        raise AssertionError(f"search JSON 查询数据错误：{report!r}")
    results = data.get("results")
    if not isinstance(results, list):
        raise TypeError(f"search JSON 缺少 results 列表：{report!r}")
    match = next(
        (item for item in results if item.get("qualname") == qualname),
        None,
    )
    if match is None:
        raise AssertionError(f"搜索没有找到 {qualname}：{report!r}")
    if match.get("path") != path or source_fragment not in str(
        match.get("source", "")
    ):
        raise AssertionError(f"搜索结果没有反映预期文件与源码：{match!r}")


def _assert_old_symbol_not_searchable(result: subprocess.CompletedProcess[str]) -> None:
    report = _parse_json_output(result, description="旧符号 search --format json")
    data = report.get("data")
    results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(results, list) or results:
        raise AssertionError(f"删除的 obsolete 符号仍可搜索：{report!r}")


def _assert_no_change_refresh(atlas: Path) -> None:
    data = _read_index(atlas)
    summary = data.get("incremental")
    if not isinstance(summary, dict):
        raise TypeError("重复刷新后索引缺少增量摘要")
    if summary.get("updated") != 0 or summary.get("deleted") != 0:
        raise AssertionError(f"重复刷新仍更新或删除文件：{summary!r}")
    if summary.get("failed") != 0 or summary.get("skipped") != 5:
        raise AssertionError(f"重复刷新未跳过全部现有模块：{summary!r}")
    if summary.get("changed_files") or summary.get("changed_file_details"):
        raise AssertionError(f"重复刷新报告了不存在的变化：{summary!r}")


def _assert_symlink_refresh(command: list[str], root: Path) -> None:
    project = root / "symlink-project"
    source = project / "src"
    source.mkdir(parents=True)
    catalog = source / "catalog.py"
    catalog.write_text(
        "def old_lookup():\n    return 'before'\n", encoding="utf-8"
    )
    (source / "alias.py").symlink_to(catalog.name)
    atlas = project / ".atlas"
    index_path = atlas / "index.json"
    _run(command + ["scan", str(project), "--out", str(atlas)], cwd=REPOSITORY)

    catalog.write_text(
        "def fresh_lookup():\n    return 'after'\n", encoding="utf-8"
    )
    refresh = _run(
        command
        + [
            "incremental-index",
            str(project),
            "--atlas",
            str(atlas),
            "--path",
            "src/alias.py",
            "--format",
            "json",
        ],
        cwd=REPOSITORY,
    )
    _assert_incremental_json(refresh, {"src/alias.py": "modified"})

    fresh_query = _run(
        command
        + [
            "search",
            "fresh_lookup",
            "--atlas",
            str(index_path),
            "--kind",
            "function",
            "--format",
            "json",
        ],
        cwd=REPOSITORY,
    )
    fresh_results = _parse_json_output(
        fresh_query, description="符号链接路径 search --format json"
    )["data"]["results"]
    fresh_alias = next(
        (item for item in fresh_results if item.get("path") == "src/alias.py"),
        None,
    )
    if fresh_alias is None or "return 'after'" not in str(
        fresh_alias.get("source", "")
    ):
        raise AssertionError(f"符号链接路径没有刷新为最新符号：{fresh_results!r}")

    old_query = _run(
        command
        + [
            "search",
            "old_lookup",
            "--atlas",
            str(index_path),
            "--kind",
            "function",
            "--format",
            "json",
        ],
        cwd=REPOSITORY,
    )
    old_results = _parse_json_output(
        old_query, description="旧符号 search --format json"
    )["data"]["results"]
    if any(item.get("path") == "src/alias.py" for item in old_results):
        raise AssertionError(f"符号链接路径仍能搜索到旧符号：{old_results!r}")


def main() -> int:
    command = _cli_command()
    with tempfile.TemporaryDirectory(prefix="atlas-index-refresh-") as temporary:
        project = Path(temporary) / "project"
        project.mkdir()
        _write_fixture(project)
        _initialise_git(project)

        atlas = project / ".atlas"
        index_path = atlas / "index.json"
        _run(
            command + ["scan", str(project), "--out", str(atlas)],
            cwd=REPOSITORY,
        )
        if not index_path.is_file():
            raise AssertionError("scan 没有生成 .atlas/index.json")
        _assert_initial_scan(atlas)
        initial_symbol = _run(
            command
            + [
                "search",
                "helper",
                "--atlas",
                str(index_path),
                "--kind",
                "function",
                "--format",
                "json",
            ],
            cwd=REPOSITORY,
        )
        _assert_search_json(
            initial_symbol,
            query="helper",
            path="src/app.py",
            qualname="helper",
            source_fragment="return value + 1",
        )

        _apply_fixture_changes(project)
        scoped_refresh = _run(
            command
            + [
                "incremental-index",
                str(project),
                "--atlas",
                str(atlas),
                "--path",
                "src",
                "--format",
                "json",
            ],
            cwd=REPOSITORY,
        )
        _assert_incremental_json(
            scoped_refresh,
            {
                "src/app.py": "modified",
                "src/fresh.py": "added",
                "src/legacy.py": "deleted",
            },
        )
        _assert_incremental_refresh(atlas)

        refreshed_symbol = _run(
            command
            + [
                "search",
                "helper",
                "--atlas",
                str(index_path),
                "--kind",
                "function",
                "--format",
                "json",
            ],
            cwd=REPOSITORY,
        )
        _assert_search_json(
            refreshed_symbol,
            query="helper",
            path="src/app.py",
            qualname="helper",
            source_fragment="return value + 2",
        )

        affected = _run(
            command
            + [
                "affected",
                str(project),
                "--atlas",
                str(index_path),
                "--format",
                "json",
            ],
            cwd=REPOSITORY,
        )
        _assert_affected_json(affected)

        new_symbol = _run(
            command
            + [
                "search",
                "freshly_added",
                "--atlas",
                str(index_path),
                "--kind",
                "function",
                "--format",
                "json",
            ],
            cwd=REPOSITORY,
        )
        _assert_search_json(
            new_symbol,
            query="freshly_added",
            path="src/fresh.py",
            qualname="freshly_added",
            source_fragment="fresh:{item}",
        )

        old_symbol = _run(
            command
            + [
                "search",
                "removed_legacy_entry",
                "--atlas",
                str(index_path),
                "--kind",
                "function",
                "--format",
                "json",
            ],
            cwd=REPOSITORY,
        )
        _assert_old_symbol_not_searchable(old_symbol)

        full_refresh = _run(
            command
            + [
                "incremental-index",
                str(project),
                "--atlas",
                str(index_path),
                "--format",
                "json",
            ],
            cwd=REPOSITORY,
        )
        _assert_incremental_json(
            full_refresh,
            {
                "outside.py": "modified",
                "outside_added.py": "added",
                "outside_deleted.py": "deleted",
            },
        )
        _assert_full_refresh(atlas)

        _run(
            command
            + [
                "incremental-index",
                str(project),
                "--atlas",
                str(index_path),
            ],
            cwd=REPOSITORY,
        )
        _assert_no_change_refresh(atlas)
        _assert_symlink_refresh(command, Path(temporary))

    print(
        "增量索引刷新冒烟通过：真实 CLI 已验证首次查询、修改后刷新与再次查询、"
        "新增、删除、路径范围、JSON 查询和重复刷新。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
