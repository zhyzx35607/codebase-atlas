"""通过已安装的 Atlas CLI 验证当前 Git 工作区改动影响。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


BASE_SIDE = "基准版本"
WORKTREE_SIDE = "当前工作区"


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


def _query(
    atlas: str,
    project: Path,
    environment: dict[str, str],
    base: str,
) -> dict[str, Any]:
    before = _git(
        project, environment, "status", "--porcelain=v1", "--untracked-files=all"
    )
    output = _run(
        [atlas, "impact", "--base", base, "--root", str(project), "--format", "json"],
        cwd=project.parent,
        environment=environment,
    )
    after = _git(
        project, environment, "status", "--porcelain=v1", "--untracked-files=all"
    )
    if after != before:
        raise AssertionError(
            f"atlas impact 修改了 Git 工作区状态：执行前 {before!r}，执行后 {after!r}"
        )
    try:
        report = json.loads(output)
    except ValueError as error:
        raise AssertionError(f"atlas impact 没有输出有效 JSON：\n{output}") from error
    if not isinstance(report, dict):
        raise AssertionError(f"JSON 报告应为对象：{report!r}")
    if not isinstance(report.get("changes"), list):
        raise AssertionError(f"JSON 报告缺少 changes 列表：{report!r}")
    return report


def _change(report: dict[str, Any], path: str, status: str) -> dict[str, Any]:
    matches = [item for item in report["changes"] if item.get("path") == path]
    if len(matches) != 1:
        raise AssertionError(f"变更 {path!r} 应恰好出现一次，实际为 {matches!r}")
    change = matches[0]
    if change.get("status") != status:
        raise AssertionError(
            f"{path!r} 的状态应为 {status!r}，实际为 {change.get('status')!r}"
        )
    relationships = change.get("relationships")
    if not isinstance(relationships, list):
        raise AssertionError(f"{path!r} 缺少 relationships 列表：{change!r}")
    for relationship in relationships:
        if not isinstance(relationship, dict):
            raise AssertionError(f"关系应为对象：{relationship!r}")
        if not isinstance(relationship.get("path"), str):
            raise AssertionError(f"关系缺少 path：{relationship!r}")
        if not isinstance(relationship.get("line"), int):
            raise AssertionError(f"关系缺少整数 line：{relationship!r}")
        if relationship.get("side") not in (BASE_SIDE, WORKTREE_SIDE):
            raise AssertionError(f"关系 side 不正确：{relationship!r}")
        if not isinstance(relationship.get("reason"), str):
            raise AssertionError(f"关系缺少 reason：{relationship!r}")
    return change


def _assert_relationship(change: dict[str, Any], *, path: str, side: str) -> None:
    if not any(
        relationship.get("path") == path and relationship.get("side") == side
        for relationship in change["relationships"]
    ):
        raise AssertionError(
            f"{change['path']!r} 缺少关系 path={path!r}, side={side!r}："
            f"{change['relationships']!r}"
        )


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
            "python/obsolete_client.py": "from python.obsolete import retired\n\ndef run():\n    return retired()\n",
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
        _git(project, environment, "add", "--", "python/legacy.py", "python/modern.py")

        status = _git(
            project, environment, "status", "--porcelain=v1", "--untracked-files=all"
        )
        if "M  python/core.py" not in status or " M rust/src/core.rs" not in status:
            raise AssertionError(f"夹具应包含暂存与未暂存源码改动：\n{status}")

        report = _query(atlas, project, environment, base_revision)
        if report.get("base_revision") != base_revision:
            raise AssertionError(
                f"base_revision 应为显式基准 {base_revision!r}，实际为 "
                f"{report.get('base_revision')!r}"
            )

        python_change = _change(report, "python/core.py", "M")
        _assert_relationship(python_change, path="python/client.py", side=WORKTREE_SIDE)
        rust_change = _change(report, "rust/src/core.rs", "M")
        _assert_relationship(rust_change, path="rust/src/client.rs", side=WORKTREE_SIDE)

        deleted_change = _change(report, "python/obsolete.py", "D")
        _assert_relationship(
            deleted_change, path="python/obsolete_client.py", side=BASE_SIDE
        )
        renamed_change = _change(report, "python/modern.py", "R")
        if renamed_change.get("old_path") != "python/legacy.py":
            raise AssertionError(
                f"rename 应保留 old_path='python/legacy.py'：{renamed_change!r}"
            )
        _assert_relationship(
            renamed_change, path="python/legacy_client.py", side=BASE_SIDE
        )
        _assert_relationship(
            renamed_change, path="python/modern_client.py", side=WORKTREE_SIDE
        )

        relationship_paths = {
            relationship["path"]
            for change in report["changes"]
            for relationship in change["relationships"]
        }
        if "python/unrelated.py" in relationship_paths:
            raise AssertionError("无依赖关系的 unrelated.py 不应出现在影响位置中")

        clean_revision = _commit(project, environment, "finish worktree changes")
        clean_report = _query(atlas, project, environment, clean_revision)
        if clean_report.get("base_revision") != clean_revision:
            raise AssertionError(
                f"no-change 报告基准不正确：{clean_report.get('base_revision')!r}"
            )
        if clean_report["changes"]:
            raise AssertionError(
                f"干净工作区应返回空 changes：{clean_report['changes']!r}"
            )

    print(
        "Atlas Git impact 冒烟通过：Python/Rust、暂存/未暂存、删除、重命名及只读状态均已核对。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
