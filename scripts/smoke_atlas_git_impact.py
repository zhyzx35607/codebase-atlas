"""通过已安装的 Atlas CLI 验证 Git 提交与工作区模块影响。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


def _run(command: list[str], *, cwd: Path, environment: dict[str, str]) -> str:
    result = subprocess.run(
        command,
        cwd=cwd,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if result.returncode:
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{command!r}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result.stdout


def _git(project: Path, environment: dict[str, str], *arguments: str) -> str:
    return _run(
        ["git", "-C", str(project), *arguments], cwd=project, environment=environment
    )


def _commit(project: Path, environment: dict[str, str], message: str) -> str:
    _git(project, environment, "add", "--all")
    _git(project, environment, "commit", "--quiet", "-m", message)
    return _git(project, environment, "rev-parse", "HEAD").strip()


def _repository_state(project: Path, environment: dict[str, str]) -> tuple[str, ...]:
    return (
        _git(project, environment, "rev-parse", "HEAD").strip(),
        _git(project, environment, "status", "--porcelain=v1", "--untracked-files=all"),
        _git(project, environment, "ls-files", "-s"),
    )


def _query(
    atlas: str,
    project: Path,
    environment: dict[str, str],
    base: str,
    *,
    head: str | None = None,
) -> dict[str, Any]:
    before = _repository_state(project, environment)
    command = [atlas, "impact", "--base", base, "--root", str(project)]
    if head is not None:
        command.extend(("--head", head))
    command.extend(("--format", "json"))
    output = _run(command, cwd=project.parent, environment=environment)
    after = _repository_state(project, environment)
    if after != before:
        raise AssertionError(
            f"atlas impact 修改了 Git 仓库状态：执行前 {before!r}，执行后 {after!r}"
        )
    try:
        report = json.loads(output)
    except ValueError as error:
        raise AssertionError(f"atlas impact 没有输出有效 JSON：\n{output}") from error
    if not isinstance(report, dict):
        raise TypeError(f"JSON 报告应为对象：{report!r}")
    files = report.get("files")
    if not isinstance(files, list) or any(
        not isinstance(item, dict)
        or not isinstance(item.get("path"), str)
        or not isinstance(item.get("status"), str)
        for item in files
    ):
        raise AssertionError(f"JSON 报告缺少有效 files 列表：{report!r}")
    for field in ("changed_files", "deleted_files", "changed_modules", "impacts"):
        if not isinstance(report.get(field), list):
            raise TypeError(f"JSON 报告缺少 {field} 列表：{report!r}")
    return report


def _assert_files(report: dict[str, Any], expected: dict[str, str]) -> None:
    files = report["files"]
    actual = {item["path"]: item["status"] for item in files}
    if len(actual) != len(files) or actual != expected:
        raise AssertionError(f"文件状态不符：预期 {expected!r}，实际 {actual!r}")
    if report["changed_files"] != sorted(expected):
        raise AssertionError(
            f"changed_files 不符：预期 {sorted(expected)!r}，"
            f"实际 {report['changed_files']!r}"
        )
    deleted = sorted(path for path, status in expected.items() if status == "D")
    if report["deleted_files"] != deleted:
        raise AssertionError(
            f"deleted_files 不符：预期 {deleted!r}，实际 {report['deleted_files']!r}"
        )


def _module_id(report: dict[str, Any], path: str) -> str:
    matches = [
        module for module in report["changed_modules"] if module.get("path") == path
    ]
    if len(matches) != 1 or not isinstance(matches[0].get("id"), str):
        raise AssertionError(f"变更模块 {path!r} 应恰好匹配一次：{matches!r}")
    return matches[0]["id"]


def _assert_impact(
    report: dict[str, Any], *, dependent_path: str, changed_path: str
) -> None:
    changed_module = _module_id(report, changed_path)
    if not any(
        impact.get("changed_module") == changed_module
        and impact.get("module", {}).get("path") == dependent_path
        for impact in report["impacts"]
    ):
        raise AssertionError(
            f"{dependent_path!r} 未被识别为 {changed_path!r} 的依赖影响："
            f"{report['impacts']!r}"
        )


def _assert_empty(report: dict[str, Any]) -> None:
    for field in (
        "files",
        "changed_files",
        "deleted_files",
        "changed_modules",
        "unmatched_files",
        "impacts",
        "direct_impacts",
        "indirect_impacts",
    ):
        if report.get(field) != []:
            raise AssertionError(f"空改动的 {field} 应为空：{report.get(field)!r}")


def _installed_atlas() -> str:
    executable = shutil.which("atlas")
    if executable is None:
        raise RuntimeError(
            "未找到已安装的 atlas 正式入口；请先安装项目，再运行此冒烟脚本。"
        )
    return executable


def main() -> int:
    atlas = _installed_atlas()
    with tempfile.TemporaryDirectory(prefix="atlas-git-impact-") as temporary:
        project = Path(temporary) / "repository"
        project.mkdir()
        environment = os.environ.copy()
        for variable in ("PYTHONPATH", "PYTHONHOME"):
            environment.pop(variable, None)
        environment.update(
            GIT_OPTIONAL_LOCKS="0",
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            PYTHONDONTWRITEBYTECODE="1",
            PYTHONNOUSERSITE="1",
        )

        _git(project, environment, "init", "--quiet", "--template=")
        for key, value in (
            ("user.name", "Atlas Smoke"),
            ("user.email", "atlas-smoke@example.invalid"),
            ("commit.gpgsign", "false"),
            ("core.autocrlf", "false"),
        ):
            _git(project, environment, "config", key, value)

        files = {
            "python/__init__.py": "",
            "python/core.py": "def calculate(value):\n    return value + 1\n",
            "python/client.py": "from python.core import calculate\n\ndef run():\n    return calculate(1)\n",
            "python/obsolete.py": "def retired():\n    return 'old'\n",
            "python/legacy.py": "def legacy():\n    return 'legacy'\n",
            "python/legacy_client.py": "from python.legacy import legacy\n\ndef run():\n    return legacy()\n",
            "python/modern_client.py": "def run():\n    return None\n",
            "python/unrelated.py": "def independent():\n    return None\n",
            "rust/src/lib.rs": "pub mod client;\npub mod core;\n",
            "rust/src/core.rs": "pub fn calculate(value: i32) -> i32 { value + 1 }\n",
            "rust/src/client.rs": "use crate::core::calculate;\n\npub fn run() -> i32 { calculate(1) }\n",
        }
        for relative, content in files.items():
            path = project / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        base_revision = _commit(project, environment, "initial source tree")

        (project / "python/revision.py").write_text(
            "def selected():\n    return 1\n", encoding="utf-8"
        )
        (project / "python/revision_client.py").write_text(
            "from python.revision import selected\n\ndef run():\n    return selected()\n",
            encoding="utf-8",
        )
        target_revision = _commit(project, environment, "add revision modules")
        commit_report = _query(
            atlas, project, environment, base_revision, head=target_revision
        )
        if (
            commit_report.get("base_revision") != base_revision
            or commit_report.get("head_revision") != target_revision
        ):
            raise AssertionError(f"本地提交范围不符：{commit_report!r}")
        _assert_files(
            commit_report,
            {"python/revision.py": "A", "python/revision_client.py": "A"},
        )
        _assert_impact(
            commit_report,
            dependent_path="python/revision_client.py",
            changed_path="python/revision.py",
        )

        clean_report = _query(atlas, project, environment, "HEAD")
        if clean_report.get("base_revision") != target_revision:
            raise AssertionError(f"--base HEAD 未解析到当前提交：{clean_report!r}")
        _assert_empty(clean_report)

        (project / "python/core.py").write_text(
            "def calculate(value):\n    return value + 2\n", encoding="utf-8"
        )
        _git(project, environment, "add", "--", "python/core.py")
        (project / "rust/src/core.rs").write_text(
            "pub fn calculate(value: i32) -> i32 { value + 2 }\n", encoding="utf-8"
        )
        (project / "python/obsolete.py").unlink()
        (project / "python/legacy.py").rename(project / "python/modern.py")
        (project / "python/modern_client.py").write_text(
            "from python.modern import legacy\n\ndef run():\n    return legacy()\n",
            encoding="utf-8",
        )
        (project / "python/added.py").write_text(
            "def added():\n    return None\n", encoding="utf-8"
        )
        _git(
            project,
            environment,
            "add",
            "-A",
            "--",
            "python/legacy.py",
            "python/modern.py",
        )
        status = _git(
            project, environment, "status", "--porcelain=v1", "--untracked-files=all"
        )
        if "M  python/core.py" not in status or " M rust/src/core.rs" not in status:
            raise AssertionError(f"夹具应包含暂存与未暂存源码改动：\n{status}")

        worktree_report = _query(atlas, project, environment, "HEAD")
        if worktree_report.get("base_revision") != target_revision:
            raise AssertionError(f"工作区比较基准不符：{worktree_report!r}")
        _assert_files(
            worktree_report,
            {
                "python/added.py": "A",
                "python/core.py": "M",
                "python/legacy.py": "D",
                "python/modern.py": "A",
                "python/modern_client.py": "M",
                "python/obsolete.py": "D",
                "rust/src/core.rs": "M",
            },
        )
        _assert_impact(
            worktree_report,
            dependent_path="python/client.py",
            changed_path="python/core.py",
        )
        _assert_impact(
            worktree_report,
            dependent_path="rust/src/client.rs",
            changed_path="rust/src/core.rs",
        )
        _assert_impact(
            worktree_report,
            dependent_path="python/modern_client.py",
            changed_path="python/modern.py",
        )

        clean_revision = _commit(project, environment, "finish worktree changes")
        final_report = _query(atlas, project, environment, "HEAD")
        if final_report.get("base_revision") != clean_revision:
            raise AssertionError(f"最终空改动基准不符：{final_report!r}")
        _assert_empty(final_report)

    print(
        "Atlas Git impact 冒烟通过：本地提交、HEAD 工作区、暂存/未暂存、"
        "新增/删除/重命名、依赖链及空改动均已核对。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
