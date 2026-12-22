"""通过已安装的 atlas 入口验证 Git 提交影响查询及工作区只读性。"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


def _run(
    command: list[str],
    *,
    cwd: Path,
    environment: dict[str, str],
    announce: bool = False,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=cwd,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    if announce or result.returncode:
        print(f"命令：{shlex.join(command)}", flush=True)
        print(f"退出码：{result.returncode}", flush=True)
        print(f"标准输出：\n{result.stdout or '（无输出）'}", flush=True)
        print(f"标准错误：\n{result.stderr or '（无输出）'}", flush=True)
    return result


def _git(project: Path, environment: dict[str, str], *arguments: str) -> str:
    command = ["git", "-C", str(project), *arguments]
    result = _run(command, cwd=project, environment=environment)
    if result.returncode:
        raise RuntimeError(f"Git 命令失败：{shlex.join(command)}")
    return result.stdout


def _commit(project: Path, environment: dict[str, str], message: str) -> str:
    _git(project, environment, "add", "--all")
    _git(project, environment, "commit", "--quiet", "-m", message)
    return _git(project, environment, "rev-parse", "HEAD").strip()


def _restore(project: Path, environment: dict[str, str], commit: str) -> None:
    _git(project, environment, "reset", "--hard", commit)
    _git(project, environment, "clean", "-fd")


def _tree_snapshot(project: Path) -> tuple[tuple[str, int, str], ...]:
    entries: list[tuple[str, int, str]] = []

    def visit(directory: Path) -> None:
        for path in sorted(directory.iterdir()):
            if path == project / ".git":
                continue
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                content = os.readlink(path)
            elif stat.S_ISREG(mode):
                content = hashlib.sha256(path.read_bytes()).hexdigest()
            else:
                content = ""
            entries.append((path.relative_to(project).as_posix(), mode, content))
            if stat.S_ISDIR(mode):
                visit(path)

    visit(project)
    return tuple(entries)


def _repository_state(project: Path, environment: dict[str, str]) -> dict[str, object]:
    git_directory = Path(
        _git(project, environment, "rev-parse", "--absolute-git-dir").strip()
    )
    return {
        "HEAD": _git(project, environment, "rev-parse", "HEAD"),
        "分支": _git(project, environment, "symbolic-ref", "HEAD"),
        "引用": _git(project, environment, "show-ref"),
        "状态": _git(
            project, environment, "status", "--porcelain=v1", "--untracked-files=all"
        ),
        "索引字节": hashlib.sha256((git_directory / "index").read_bytes()).hexdigest(),
        "索引条目": _git(project, environment, "ls-files", "--stage"),
        "暂存差异": _git(
            project, environment, "diff", "--cached", "--binary", "HEAD", "--"
        ),
        "未暂存差异": _git(project, environment, "diff", "--binary", "--"),
        "工作区": _tree_snapshot(project),
    }


def _query(
    atlas: Path,
    project: Path,
    environment: dict[str, str],
    *arguments: str,
    expected_code: int = 0,
) -> subprocess.CompletedProcess[str]:
    before = _repository_state(project, environment)
    result = _run(
        [str(atlas), "impact", "--root", str(project), *arguments],
        cwd=project.parent,
        environment=environment,
        announce=True,
    )
    after = _repository_state(project, environment)
    differences = [key for key in before if before[key] != after[key]]
    if differences:
        raise AssertionError(f"查询修改了 Git 仓库：{'、'.join(differences)}")
    if result.returncode != expected_code:
        raise AssertionError(
            f"CLI 退出码错误：预期 {expected_code}，实际 {result.returncode}"
        )
    print("只读核对通过：status、index 字节/条目、暂存/未暂存差异及全部工作区内容不变")
    return result


def _json_query(
    atlas: Path,
    project: Path,
    environment: dict[str, str],
    *arguments: str,
) -> dict[str, Any]:
    result = _query(atlas, project, environment, *arguments, "--format", "json")
    try:
        report = json.loads(result.stdout)
    except ValueError as error:
        raise AssertionError(f"CLI 没有输出有效 JSON：\n{result.stdout}") from error
    if not isinstance(report, dict):
        raise TypeError(f"JSON 报告应为对象：{report!r}")
    return report


def _assert_fields(report: dict[str, Any], **expected: object) -> None:
    for key, value in expected.items():
        if report.get(key) != value:
            raise AssertionError(
                f"报告字段 {key} 不正确：预期 {value!r}，实际 {report.get(key)!r}"
            )


def _assert_text(output: str, *expected: str) -> None:
    missing = [fragment for fragment in expected if fragment not in output]
    if missing:
        raise AssertionError(f"中文文本报告缺少预期内容：{missing!r}")


def _assert_text_markdown_parity(text: str, markdown: str, *sections: str) -> None:
    def extract(report: str, section: str, *, is_markdown: bool) -> tuple[str, ...]:
        prefix = ("## " if is_markdown else "") + section + "（"
        lines = report.splitlines()
        matching_headers = [
            index for index, line in enumerate(lines) if line.startswith(prefix)
        ]
        if len(matching_headers) != 1:
            raise AssertionError(
                f"报告章节数量不正确：章节={section!r}，报告={'Markdown' if is_markdown else '终端'}"
            )
        index = matching_headers[0]
        heading = lines[index][3:] if is_markdown else lines[index]
        items: list[str] = []
        for line in lines[index + 1 :]:
            item_prefix = "- " if is_markdown else "  "
            if not line.startswith(item_prefix):
                break
            item = line[len(item_prefix) :]
            items.append(item.replace("`", "") if is_markdown else item)
        return (heading, *items)

    for section in sections:
        text_section = extract(text, section, is_markdown=False)
        markdown_section = extract(markdown, section, is_markdown=True)
        if text_section != markdown_section:
            raise AssertionError(
                "终端与 Markdown 报告结论不一致："
                f"章节={section!r}，终端={text_section!r}，Markdown={markdown_section!r}"
            )


def _assert_chain(report: dict[str, Any]) -> None:
    _assert_fields(
        report, changed_files=["common.py"], deleted_files=[], unmatched_files=[]
    )
    modules = report.get("changed_modules", [])
    if [(module.get("id"), module.get("path")) for module in modules] != [
        ("common", "common.py")
    ]:
        raise AssertionError(f"直接变更模块不正确：{modules!r}")
    impacts = report.get("impacts", [])
    actual = [
        (
            impact["module"]["id"],
            impact["module"]["path"],
            impact["changed_module"],
            impact["path"],
        )
        for impact in impacts
    ]
    expected = [
        ("app", "app.py", "common", ["app", "service", "common"]),
        ("service", "service.py", "common", ["service", "common"]),
    ]
    if sorted(actual) != expected:
        raise AssertionError(f"影响范围/依赖路径错误或包含 unrelated：{actual!r}")
    by_module = {impact["module"]["id"]: impact for impact in impacts}
    _assert_fields(
        report,
        direct_impacts=[by_module["service"]],
        indirect_impacts=[by_module["app"]],
    )


def _dirty_worktree(project: Path, environment: dict[str, str]) -> None:
    unrelated = project / "unrelated.py"
    unrelated.write_text("def unrelated():\n    return '暂存改动'\n", encoding="utf-8")
    _git(project, environment, "add", "--", "unrelated.py")
    unrelated.write_text(
        "def unrelated():\n    return '未暂存改动'\n", encoding="utf-8"
    )
    (project / "service.py").write_text(
        "def serve():\n    return '脏工作区没有依赖链'\n", encoding="utf-8"
    )
    untracked = project / "未跟踪目录"
    untracked.mkdir()
    (untracked / "原始数据.bin").write_bytes(b"\x00\xff\x01\n")
    (untracked / "空目录").mkdir()
    if os.name != "nt":
        (untracked / "指向数据").symlink_to("原始数据.bin")
    status_output = _git(
        project, environment, "status", "--porcelain=v1", "--untracked-files=all"
    )
    print(f"验收前脏工作区：\n{status_output}", flush=True)
    statuses = [line[:2] for line in status_output.splitlines()]
    if "MM" not in statuses or " M" not in statuses or "??" not in statuses:
        raise AssertionError("夹具必须同时包含暂存、未暂存和未跟踪改动")


def _installed_atlas() -> Path:
    sibling = Path(sys.executable).absolute().parent / (
        "atlas.exe" if os.name == "nt" else "atlas"
    )
    if sibling.is_file():
        return sibling
    executable = shutil.which("atlas")
    if executable:
        return Path(executable).absolute()
    raise RuntimeError(
        "未找到已安装的 atlas 正式入口；请先在隔离环境执行 python -m pip install .，"
        "再用该环境的 Python 运行本脚本（不能用 PYTHONPATH 或 python -m atlas 替代）。"
    )


def main() -> int:
    atlas = _installed_atlas()
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir())).resolve()
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-Git提交影响-", dir=temporary_root
    ) as temporary:
        root = Path(temporary)
        environment = os.environ.copy()
        for variable in ("PYTHONPATH", "PYTHONHOME"):
            environment.pop(variable, None)
        environment.update(
            GIT_OPTIONAL_LOCKS="0",
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            PYTHONDONTWRITEBYTECODE="1",
            PYTHONNOUSERSITE="1",
            TMPDIR=str(root),
            TMP=str(root),
            TEMP=str(root),
        )
        project = root / "中文 示例 项目"
        project.mkdir()
        _git(project, environment, "init", "--quiet", "--template=")
        for key, value in (
            ("user.name", "Atlas 冒烟测试"),
            ("user.email", "atlas-smoke@example.invalid"),
            ("commit.gpgsign", "false"),
            ("core.autocrlf", "false"),
        ):
            _git(project, environment, "config", key, value)
        fixtures = {
            "common.py": "def value():\n    return 1\n",
            "service.py": "import common\n\ndef serve():\n    return common.value()\n",
            "app.py": "import service\n\ndef main():\n    return service.serve()\n",
            "unrelated.py": "def unrelated():\n    return None\n",
            "README.md": "# 初始说明\n",
            "settings.atlas-smoke": "初始设置\n",
        }
        for relative, content in fixtures.items():
            (project / relative).write_text(content, encoding="utf-8")
        base = _commit(project, environment, "建立应用、服务与公共模块依赖链")
        (project / "common.py").write_text(
            "def value():\n    return 2\n", encoding="utf-8"
        )
        target = _commit(project, environment, "仅修改公共模块")
        if _git(
            project, environment, "diff", "--name-only", base, target
        ).splitlines() != ["common.py"]:
            raise AssertionError("基准和目标提交之间应仅修改 common.py")
        print(
            f"已安装 CLI：{atlas}\n临时 Git 项目：{project}\nbase：{base}\nhead：{target}"
        )

        _dirty_worktree(project, environment)
        head_alias = _json_query(
            atlas, project, environment, "--base", base, "--head", "HEAD"
        )
        _assert_fields(
            head_alias,
            base=base,
            head="HEAD",
            base_revision=base,
            head_revision=target,
        )
        _assert_chain(head_alias)
        explicit_head = _json_query(
            atlas, project, environment, "--base", base, "--head", target
        )
        _assert_fields(
            explicit_head,
            base=base,
            head=target,
            base_revision=base,
            head_revision=target,
        )
        if {**head_alias, "head": target} != explicit_head:
            raise AssertionError("显式 HEAD 的结果与目标提交不一致")
        text = _query(atlas, project, environment, "--base", base, "--head", "HEAD")
        _assert_text(
            text.stdout,
            f"提交范围：{base}（{base}） → HEAD（{target}）",
            "变更文件（1）\n  common.py\n",
            "匹配模块（1）\n  common（common.py）\n",
            "直接受影响模块（1）\n  service\n",
            "间接受影响模块（1）\n  app\n",
            "受影响下游模块（2）",
            "app（app.py）：受变更模块 common 影响；依赖路径：app → service → common",
            "service（service.py）：受变更模块 common 影响；依赖路径：service → common",
        )
        if "unrelated" in text.stdout:
            raise AssertionError("默认文本报告错误包含无关模块 unrelated")
        markdown_path = root / "module-impact.md"
        markdown_export = _query(
            atlas,
            project,
            environment,
            "--base",
            base,
            "--head",
            "HEAD",
            "--format",
            "markdown",
            "--output",
            str(markdown_path),
        )
        _assert_text(markdown_export.stdout, f"已写入影响报告：{markdown_path}")
        markdown = markdown_path.read_text(encoding="utf-8")
        _assert_text_markdown_parity(
            text.stdout,
            markdown,
            "变更文件",
            "匹配模块",
            "直接受影响模块",
            "间接受影响模块",
            "受影响下游模块",
        )
        if "unrelated" in markdown:
            raise AssertionError("Markdown 报告错误包含无关模块 unrelated")

        _restore(project, environment, target)
        (project / "service.py").write_text(
            "def serve():\n    return '当前 HEAD 不再依赖 common'\n", encoding="utf-8"
        )
        detached_graph_head = _commit(project, environment, "断开当前提交的模块依赖")
        _dirty_worktree(project, environment)
        historical = _json_query(
            atlas, project, environment, "--base", base, "--head", target
        )
        _assert_chain(historical)
        if historical != explicit_head or detached_graph_head == target:
            raise AssertionError("历史目标提交查询未独立于当前 HEAD 和脏工作区")
        empty = _json_query(
            atlas, project, environment, "--base", target, "--head", target
        )
        _assert_fields(
            empty,
            changed_files=[],
            changed_modules=[],
            deleted_files=[],
            unmatched_files=[],
            impacts=[],
            direct_impacts=[],
            indirect_impacts=[],
        )
        empty_text = _query(
            atlas, project, environment, "--base", target, "--head", target
        )
        _assert_text(
            empty_text.stdout,
            "变更文件（0）",
            "未检测到变更文件。",
            "未找到与变更文件匹配的模块。",
            "未发现依赖变更模块的下游模块。",
        )

        _restore(project, environment, target)
        for relative, content in (
            ("README.md", "# 更新中文说明\n"),
            ("settings.atlas-smoke", "更新不支持的文件\n"),
        ):
            (project / relative).write_text(content, encoding="utf-8")
        docs = _commit(project, environment, "更新文档与不支持的文件")
        _dirty_worktree(project, environment)
        unmapped = _json_query(
            atlas, project, environment, "--base", target, "--head", docs
        )
        _assert_fields(
            unmapped,
            changed_files=["README.md", "settings.atlas-smoke"],
            changed_modules=[],
            deleted_files=[],
            unmatched_files=["README.md", "settings.atlas-smoke"],
            impacts=[],
            direct_impacts=[],
            indirect_impacts=[],
        )
        unmapped_text = _query(
            atlas, project, environment, "--base", target, "--head", docs
        )
        _assert_text(
            unmapped_text.stdout,
            "未匹配文件（2）\n  README.md\n  settings.atlas-smoke\n",
            "未找到与变更文件匹配的模块。",
            "未发现依赖变更模块的下游模块。",
        )

        _restore(project, environment, docs)
        _git(project, environment, "rm", "--", "common.py")
        deleted = _commit(project, environment, "删除公共模块")
        _dirty_worktree(project, environment)
        deletion = _json_query(
            atlas, project, environment, "--base", docs, "--head", deleted
        )
        _assert_fields(
            deletion,
            changed_files=["common.py"],
            changed_modules=[],
            deleted_files=["common.py"],
            unmatched_files=[],
            impacts=[],
            direct_impacts=[],
            indirect_impacts=[],
        )
        deletion_text = _query(
            atlas, project, environment, "--base", docs, "--head", deleted
        )
        _assert_text(
            deletion_text.stdout,
            "已删除文件（1，未在目标提交图中映射）\n  common.py\n",
            "未找到与变更文件匹配的模块。",
            "未发现依赖变更模块的下游模块。",
        )
        deleted_markdown_path = root / "deleted-module-impact.md"
        deleted_markdown_export = _query(
            atlas,
            project,
            environment,
            "--base",
            docs,
            "--head",
            deleted,
            "--format",
            "markdown",
            "--output",
            str(deleted_markdown_path),
        )
        _assert_text(
            deleted_markdown_export.stdout,
            f"已写入影响报告：{deleted_markdown_path}",
        )
        deleted_markdown = deleted_markdown_path.read_text(encoding="utf-8")
        _assert_text_markdown_parity(
            deletion_text.stdout,
            deleted_markdown,
            "已删除文件",
        )
    print(
        "Git 提交影响冒烟通过：正式安装入口、默认 HEAD、直接/间接依赖路径、"
        "历史目标提交图、无差异、删除与未映射文件，以及脏工作区逐次只读核对。"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Git 提交影响冒烟失败：{error}", file=sys.stderr)
        raise SystemExit(1) from error
