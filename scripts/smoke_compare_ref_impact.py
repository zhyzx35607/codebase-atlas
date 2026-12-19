"""在临时 Git 仓库中验证两个 ref 之间的模块影响分析。"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _environment() -> dict[str, str]:
    environment = os.environ.copy()
    source = str(REPOSITORY / "src")
    current = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = os.pathsep.join(
        item for item in (source, current) if item
    )
    environment["GIT_OPTIONAL_LOCKS"] = "0"
    return environment


def _git(project: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(project), *arguments],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=_environment(),
    )
    return result.stdout.strip()


def _commit(project: Path, message: str) -> str:
    _git(project, "add", "--all")
    _git(project, "commit", "--quiet", "-m", message)
    return _git(project, "rev-parse", "HEAD")


def _tree_digest(directory: Path) -> str:
    digest = hashlib.sha256()

    def visit(current: Path) -> None:
        for entry in sorted(os.scandir(current), key=lambda item: item.name):
            path = Path(entry.path)
            relative = path.relative_to(directory).as_posix()
            if relative == ".git" or relative.startswith(".git/"):
                continue
            digest.update(os.fsencode(relative) + b"\0")
            if entry.is_symlink():
                digest.update(b"symlink\0" + os.fsencode(os.readlink(path)))
            elif entry.is_dir(follow_symlinks=False):
                digest.update(b"directory\0")
                visit(path)
            elif entry.is_file(follow_symlinks=False):
                digest.update(b"file\0" + path.read_bytes())
            else:
                digest.update(b"other\0")
            digest.update(b"\0")

    visit(directory)
    return digest.hexdigest()


def _repository_state(project: Path) -> dict[str, str]:
    git_directory = Path(_git(project, "rev-parse", "--absolute-git-dir"))
    return {
        "head": _git(project, "rev-parse", "HEAD"),
        "branch": _git(project, "branch", "--show-current"),
        "branches": _git(project, "for-each-ref", "--format=%(refname) %(objectname)"),
        "status": _git(project, "status", "--porcelain=v1", "--untracked-files=all"),
        "index": hashlib.sha256((git_directory / "index").read_bytes()).hexdigest(),
        "worktree": _tree_digest(project),
    }


def _run_cli(*arguments: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "atlas", *arguments]
    return subprocess.run(
        command,
        cwd=REPOSITORY,
        env=_environment(),
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )


def _run_read_only(
    project: Path, atlas_index: Path, *arguments: str, expect_success: bool = True
) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "atlas", *arguments]
    before = _repository_state(project)
    atlas_before = _tree_digest(atlas_index)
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
    after = _repository_state(project)
    atlas_after = _tree_digest(atlas_index)
    if after != before:
        raise AssertionError(
            f"{' '.join(command)} 修改了 Git 仓库状态：{before!r} -> {after!r}"
        )
    if atlas_after != atlas_before:
        raise AssertionError(f"{' '.join(command)} 修改了 Atlas 索引")
    if expect_success and result.returncode:
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    if not expect_success and result.returncode == 0:
        raise AssertionError(
            f"命令应失败：{' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _write_fixture(project: Path) -> tuple[Path, Path]:
    app = project / "app"
    app.mkdir(parents=True)
    (app / "__init__.py").write_text('"""Smoke fixture."""\n', encoding="utf-8")
    pricing = app / "pricing.py"
    pricing.write_text(
        "def calculate_price(amount):\n    return amount * 1.0\n",
        encoding="utf-8",
    )
    (app / "checkout.py").write_text(
        "from app.pricing import calculate_price\n\n"
        "def checkout(amount):\n"
        "    return calculate_price(amount)\n",
        encoding="utf-8",
    )
    (app / "api.py").write_text(
        "from app.checkout import checkout\n\n"
        "def handle_request(amount):\n"
        "    return checkout(amount)\n",
        encoding="utf-8",
    )
    (app / "isolated.py").write_text(
        "def isolated(value):\n    return value\n", encoding="utf-8"
    )
    docs = project / "docs"
    docs.mkdir()
    guide = docs / "guide.md"
    guide.write_text("# Initial guide\n", encoding="utf-8")
    return pricing, guide


def _assert_json_report(output: str) -> dict[str, object]:
    try:
        report = json.loads(output)
    except ValueError as error:
        raise AssertionError(f"JSON 报告无法解析：\n{output}") from error
    if not isinstance(report, dict):
        raise TypeError(f"JSON 报告不是对象：{report!r}")
    return report


def _assert_impacts(report: dict[str, object]) -> list[object]:
    impacts = report.get("impacts")
    if not isinstance(impacts, list):
        raise TypeError(f"JSON 报告缺少 impacts 数组：{report!r}")
    return impacts


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-compare-ref-impact-") as temporary:
        root = Path(temporary)
        project = root / "project"
        project.mkdir()
        _git(project, "init", "--quiet", "--template=")
        _git(project, "config", "user.name", "Atlas Smoke")
        _git(project, "config", "user.email", "atlas-smoke@example.invalid")
        pricing, guide = _write_fixture(project)
        base_commit = _commit(project, "建立模块依赖链")
        _git(project, "branch", "-M", "main")
        _git(project, "checkout", "-b", "feature")

        pricing.write_text(
            "def calculate_price(amount):\n    return amount * 1.2\n",
            encoding="utf-8",
        )
        guide.write_text("# Updated guide\n", encoding="utf-8")
        head_commit = _commit(project, "更新价格与说明")
        if _git(project, "branch", "--show-current") != "feature":
            raise AssertionError("目标提交没有位于 feature 分支")
        if base_commit == head_commit:
            raise AssertionError("真实 Git 提交没有产生不同的 base/head")

        atlas_index = root / "atlas-index"
        scan = _run_cli("scan", str(project), "--out", str(atlas_index))
        if scan.returncode:
            raise RuntimeError(
                f"索引命令失败（{scan.returncode}）：\n"
                f"stdout:\n{scan.stdout}\nstderr:\n{scan.stderr}"
            )
        if not (atlas_index / "index.json").is_file():
            raise AssertionError("scan 没有生成 index.json")

        common = (
            "change-module-impact",
            "--repo",
            str(project),
            "--atlas",
            str(atlas_index),
        )
        comparison = _run_read_only(
            project,
            atlas_index,
            *common,
            "--base",
            "main",
            "--head",
            "feature",
            "--format",
            "json",
        )
        report = _assert_json_report(comparison.stdout)
        if report.get("changed_files") != ["app/pricing.py", "docs/guide.md"]:
            raise AssertionError(f"差异文件不正确：{report.get('changed_files')!r}")
        changed_modules = report.get("changed_modules")
        if not isinstance(changed_modules, list) or [
            module.get("id") for module in changed_modules if isinstance(module, dict)
        ] != ["app.pricing"]:
            raise AssertionError(f"匹配模块不正确：{changed_modules!r}")
        if report.get("unmatched_files") != ["docs/guide.md"]:
            raise AssertionError(f"未匹配文件不正确：{report.get('unmatched_files')!r}")
        impacts = _assert_impacts(report)
        paths = {
            impact.get("module", {}).get("id"): impact.get("path")
            for impact in impacts
            if isinstance(impact, dict) and isinstance(impact.get("module"), dict)
        }
        expected_paths = {
            "app.api": ["app.api", "app.checkout", "app.pricing"],
            "app.checkout": ["app.checkout", "app.pricing"],
        }
        if paths != expected_paths:
            raise AssertionError(f"下游依赖路径不正确：{paths!r}")
        if {
            impact.get("changed_module")
            for impact in impacts
            if isinstance(impact, dict)
        } != {"app.pricing"}:
            raise AssertionError(f"影响来源模块不正确：{impacts!r}")

        empty = _run_read_only(
            project,
            atlas_index,
            *common,
            "--base",
            "feature",
            "--head",
            "feature",
            "--format",
            "json",
        )
        empty_report = _assert_json_report(empty.stdout)
        if any(
            empty_report.get(key) != []
            for key in (
                "changed_files",
                "changed_modules",
                "unmatched_files",
                "impacts",
            )
        ):
            raise AssertionError(f"相同 ref 应产生空差异：{empty_report!r}")

        invalid = _run_read_only(
            project,
            atlas_index,
            *common,
            "--base",
            "missing-base-ref",
            "--head",
            "feature",
            expect_success=False,
        )
        if invalid.returncode != 2:
            raise AssertionError(f"坏 ref 应以状态 2 退出：{invalid.returncode}")
        error = f"{invalid.stdout}\n{invalid.stderr}"
        if "无法解析 base 修订" not in error or "missing-base-ref" not in error:
            raise AssertionError(f"坏 ref 错误信息不正确：\n{error}")

    print(
        "跨 ref 模块影响冒烟通过：已核对真实 Git 差异、下游依赖路径、"
        "未匹配文件、空差异、坏 ref，以及查询前后的仓库和索引状态。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
