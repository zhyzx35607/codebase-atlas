"""用真实 Git 仓库验证暂存模块引用导航、Markdown 与只读性。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
ENVIRONMENT = {
    **os.environ,
    "GIT_OPTIONAL_LOCKS": "0",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONIOENCODING": "utf-8",
}


def _run_command(
    repo: Path, command: list[str], cwd: Path
) -> subprocess.CompletedProcess[bytes]:
    commands = repo.parent / "commands"
    commands.mkdir(exist_ok=True)
    evidence = commands / f"{len(tuple(commands.iterdir())) + 1:04d}"
    evidence.mkdir()
    metadata = {"command": command, "cwd": str(cwd), "returncode": None}
    manifest = evidence / "command.json"
    manifest.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            env=ENVIRONMENT,
            check=False,
            capture_output=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired as error:
        (evidence / "stdout.txt").write_bytes(error.stdout or b"")
        (evidence / "stderr.txt").write_bytes(error.stderr or b"")
        metadata["error"] = "命令执行超过 60 秒"
        manifest.write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        raise AssertionError(f"命令执行超时，完整证据保存在 {evidence}") from error
    (evidence / "stdout.txt").write_bytes(result.stdout)
    (evidence / "stderr.txt").write_bytes(result.stderr)
    metadata["returncode"] = result.returncode
    manifest.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return result


def _git(repo: Path, *arguments: str) -> bytes:
    result = _run_command(
        repo,
        ["git", "--no-optional-locks", "-C", str(repo), *arguments],
        repo,
    )
    assert result.returncode == 0, (
        f"Git 命令执行失败（{result.returncode}），参数为 {arguments!r}\n"
        f"标准输出为 {result.stdout!r}\n标准错误为 {result.stderr!r}"
    )
    return result.stdout


def _tree_digest(directory: Path) -> str:
    digest = hashlib.sha256()

    def visit(current: Path) -> None:
        with os.scandir(current) as entries:
            children = sorted(entries, key=lambda item: item.name)
        for entry in children:
            path = Path(entry.path)
            relative = path.relative_to(directory).as_posix()
            if relative == ".git":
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


def _repository_state(repo: Path) -> dict[str, bytes | str]:
    git_directory = Path(
        os.fsdecode(_git(repo, "rev-parse", "--absolute-git-dir")).strip()
    )
    return {
        "HEAD": _git(repo, "rev-parse", "HEAD"),
        "Git 状态": _git(repo, "status", "--porcelain=v1", "--untracked-files=all"),
        "暂存项": _git(repo, "ls-files", "--stage"),
        "暂存补丁": _git(
            repo,
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--cached",
            "--binary",
            "HEAD",
            "--",
        ),
        "未暂存补丁": _git(
            repo, "diff", "--no-ext-diff", "--no-textconv", "--binary", "--"
        ),
        "索引文件摘要": hashlib.sha256(
            (git_directory / "index").read_bytes()
        ).hexdigest(),
        "Git 元数据摘要": _tree_digest(git_directory),
        "工作树摘要": _tree_digest(repo),
    }


def _run_cli(repo: Path, output: Path | None = None) -> str:
    arguments = [
        sys.executable,
        "-m",
        "atlas",
        "working-tree-impact",
        "--repo",
        str(repo),
        "--scope",
        "staged",
    ]
    if output is not None:
        destination = output.resolve()
        assert destination != repo and repo not in destination.parents, (
            f"Markdown 报告路径必须位于仓库外，实际为 {output}"
        )
        arguments.extend(("--output", str(output)))
    assert not (repo / ".atlas").exists(), "运行 CLI 前发现了预建 Atlas 索引"
    before = _repository_state(repo)
    result = _run_command(repo, arguments, REPOSITORY)
    after = _repository_state(repo)
    stdout = result.stdout.decode("utf-8")
    stderr = result.stderr.decode("utf-8")
    details = (
        f"命令为 {arguments!r}\n返回码为 {result.returncode}\n"
        f"标准输出为\n{stdout}\n标准错误为\n{stderr}"
    )
    changed = [key for key in before if before[key] != after[key]]
    assert not changed, f"Atlas 修改了测试仓库的 {changed!r}\n{details}"
    assert not (repo / ".atlas").exists(), f"Atlas 创建了索引目录\n{details}"
    assert result.returncode == 0, f"Atlas 命令执行失败\n{details}"
    return stdout


def _assert_contains(output: str, *expected: str) -> None:
    missing = [item for item in expected if item not in output]
    assert not missing, f"报告缺少 {missing!r}\n{output}"


def _assert_excludes(output: str, *unexpected: str) -> None:
    present = [item for item in unexpected if item in output]
    assert not present, f"报告包含范围外的内容 {present!r}\n{output}"


def _reports(repo: Path, name: str) -> tuple[str, str]:
    markdown_path = repo.parent / "reports" / f"{name}.md"
    terminal = _run_cli(repo, markdown_path)
    assert markdown_path.is_file(), f"Markdown 报告没有生成，路径为 {markdown_path}"
    markdown = markdown_path.read_text(encoding="utf-8")
    _assert_contains(terminal, f"已生成工作区改动影响检查清单：{markdown_path}")
    positions = re.compile(r"pkg/[A-Za-z_]+\.py:\d+(?:-\d+)?")
    terminal_positions = set(positions.findall(terminal))
    markdown_positions = set(positions.findall(markdown))
    assert terminal_positions == markdown_positions, (
        "终端与 Markdown 的源码位置不一致\n"
        f"终端为 {terminal_positions!r}\nMarkdown 为 {markdown_positions!r}"
    )
    paths = re.compile(r"pkg/[A-Za-z_]+\.py|notes\.txt")
    assert set(paths.findall(terminal)) == set(paths.findall(markdown)), (
        f"终端与 Markdown 的文件清单不一致\n终端为\n{terminal}\nMarkdown 为\n{markdown}"
    )
    return terminal, markdown


def _assert_empty(repo: Path, name: str | None = None) -> None:
    reports = (_run_cli(repo),) if name is None else _reports(repo, name)
    for report in reports:
        _assert_contains(report, "没有发现暂存文件。")
        _assert_excludes(report, "直接引用模块", "pkg/", "notes.txt")


def _initialize_repository(repo: Path) -> None:
    package = repo / "pkg"
    package.mkdir(parents=True)
    _git(repo, "init", "--quiet", "--template=")
    _git(repo, "config", "user.name", "Atlas Smoke")
    _git(repo, "config", "user.email", "atlas-smoke@example.invalid")
    _git(repo, "config", "commit.gpgsign", "false")
    _git(repo, "config", "core.autocrlf", "false")
    fixtures = {
        "pkg/__init__.py": "",
        "pkg/service.py": (
            '"""基线服务。"""\n\ndef calculate(amount):\n    return amount * 0.1\n'
        ),
        "pkg/existing.py": (
            '"""已知调用方。"""\nfrom pkg import service\n\n'
            "def known_user(amount):\n    return service.calculate(amount)\n"
        ),
        "pkg/removed_client.py": (
            '"""将被删除的调用方。"""\n'
            "from pkg.service import calculate as deleted_calculate\n\n"
            "def deleted_user(amount):\n    return deleted_calculate(amount)\n"
        ),
        "pkg/other.py": "def alternate(amount):\n    return amount\n",
        "pkg/legacy.py": "def archived(amount):\n    return amount + 1\n",
        "pkg/legacy_user.py": (
            '"""旧路径调用方。"""\nfrom pkg.legacy import archived\n\n'
            "def legacy_user(amount):\n    return archived(amount)\n"
        ),
        "pkg/retired.py": "def retired(amount):\n    return amount - 1\n",
        "pkg/retired_user.py": (
            '"""删除目标调用方。"""\nfrom pkg.retired import retired\n\n'
            "def retired_user(amount):\n    return retired(amount)\n"
        ),
        "notes.txt": "原始说明。\n",
    }
    for relative, content in fixtures.items():
        (repo / relative).write_text(content, encoding="utf-8")
    _git(repo, "add", "--all")
    _git(repo, "commit", "--quiet", "-m", "建立暂存审查冒烟基线")


def _check_partial_staging(repo: Path) -> None:
    service = repo / "pkg" / "service.py"
    baseline = service.read_text(encoding="utf-8")
    service.write_text(baseline.replace("0.1", "0.15"), encoding="utf-8")
    _assert_empty(repo)
    service.write_text(baseline.replace("0.1", "0.2"), encoding="utf-8")
    new_client = repo / "pkg" / "new_client.py"
    staged_client = (
        '"""暂存新增调用方。"""\n\nfrom pkg.service import calculate\n\n'
        "def staged_user(amount):\n    return calculate(amount)\n"
    )
    new_client.write_text(staged_client, encoding="utf-8")
    _git(repo, "rm", "--", "pkg/removed_client.py")
    (repo / "notes.txt").write_text("暂存说明。\n", encoding="utf-8")
    _git(repo, "add", "--", "pkg/service.py", "pkg/new_client.py", "notes.txt")
    assert _git(repo, "show", ":pkg/new_client.py").decode("utf-8") == staged_client, (
        "暂存新增调用方的夹具内容不正确"
    )

    service.write_text(
        "# 未暂存服务标记\n\n" + baseline.replace("0.1", "0.3"), encoding="utf-8"
    )
    new_client.write_text(
        "# 未暂存调用方标记\n\n"
        + staged_client.replace(
            "pkg.service import calculate", "pkg.other import alternate"
        ).replace("calculate(amount)", "alternate(amount)"),
        encoding="utf-8",
    )
    (repo / "notes.txt").write_text("未暂存的新说明。\n", encoding="utf-8")
    (repo / "pkg" / "untracked_client.py").write_text(
        "from pkg.service import calculate as untracked_calculate\n",
        encoding="utf-8",
    )

    terminal, markdown = _reports(repo, "partial-staging")
    for report in (terminal, markdown):
        _assert_contains(
            report,
            "暂存文件审查导航",
            "直接引用模块",
            "pkg/service.py",
            "pkg/new_client.py",
            "pkg/removed_client.py",
            "notes.txt",
            "pkg/existing.py:2",
            "from pkg import service",
            "pkg/new_client.py:3",
            "from pkg.service import calculate",
        )
        _assert_contains(
            report.replace("`", ""),
            "pkg/service.py（M）",
            "pkg/new_client.py（A）",
            "pkg/removed_client.py（D）",
            "notes.txt（M）",
        )
        _assert_excludes(
            report,
            "未暂存服务标记",
            "未暂存调用方标记",
            "from pkg.other import alternate",
            "return amount * 0.3",
            "未暂存的新说明",
            "pkg/new_client.py:5",
            "untracked_client",
            "deleted_calculate",
            "pkg/removed_client.py:2",
        )
    _assert_contains(
        markdown,
        "# 暂存文件审查导航",
        "```python",
        "## [ ] `notes.txt`（M） "
        "当前模块分析仅支持 Python（.py）和 Rust（.rs）源码文件。",
    )
    _git(repo, "commit", "--quiet", "-m", "仅提交暂存区审查样本")
    assert _git(repo, "status", "--porcelain=v1"), "提交后应保留未暂存与未跟踪夹具"
    _assert_empty(repo, "dirty-tree-empty-index")


def _check_renames_and_deletions(repo: Path) -> None:
    _git(repo, "mv", "pkg/legacy.py", "pkg/renamed_legacy.py")
    legacy_user = repo / "pkg" / "legacy_user.py"
    staged_user = legacy_user.read_text(encoding="utf-8").replace(
        "from pkg.legacy import archived", "from pkg.renamed_legacy import archived"
    )
    legacy_user.write_text(staged_user, encoding="utf-8")
    _git(repo, "add", "--", "pkg/legacy_user.py")
    _git(repo, "rm", "--", "pkg/retired.py")
    legacy_user.write_text(
        "# 未暂存重命名调用方标记\n\n"
        + staged_user.replace(
            "from pkg.renamed_legacy import archived", "from pkg.other import alternate"
        ).replace("archived(amount)", "alternate(amount)"),
        encoding="utf-8",
    )
    for report in _reports(repo, "renamed-deleted"):
        _assert_contains(
            report,
            "pkg/legacy.py",
            "pkg/renamed_legacy.py",
            "pkg/legacy_user.py",
            "pkg/retired.py",
            "pkg/legacy_user.py:2",
            "from pkg.renamed_legacy import archived",
            "pkg/retired_user.py:2",
            "from pkg.retired import retired",
            "删除",
        )
        _assert_contains(
            report.replace("`", ""),
            "pkg/legacy.py → pkg/renamed_legacy.py（R）",
            "pkg/legacy_user.py（M）",
            "pkg/retired.py（D）",
            "依据 HEAD 原模块身份匹配暂存导入。",
        )
        _assert_excludes(
            report,
            "未暂存重命名调用方标记",
            "from pkg.other import alternate",
            "pkg/legacy_user.py:4",
            "pkg/legacy_user.py:5",
            "untracked_client",
            "deleted_calculate",
        )
    _git(repo, "commit", "--quiet", "-m", "提交暂存重命名与删除样本")
    _assert_empty(repo)


def main() -> int:
    root = Path(
        tempfile.mkdtemp(
            prefix="atlas-staged-review-", dir=os.environ.get("TMPDIR") or None
        )
    ).resolve()
    repo = root / "project"
    (root / "reports").mkdir()
    try:
        _initialize_repository(repo)
        _assert_empty(repo, "clean")
        _check_partial_staging(repo)
        _check_renames_and_deletions(repo)
    finally:
        print(f"冒烟夹具、Markdown 与完整命令日志已保存在 {root}", flush=True)
    print(
        "Atlas 暂存审查冒烟通过，已核对直接模块引用、暂存新增与删除调用方、"
        "部分暂存隔离、重命名与删除、中文说明、Markdown、空暂存区及 Git 只读性。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
