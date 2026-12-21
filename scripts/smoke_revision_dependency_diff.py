"""Verify installed revision dependency diffs against a disposable Git project."""

from __future__ import annotations

import hashlib
import os
import re
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
ORDERS_PATH = "storefront/orders.py"
CHECKOUT_PATH = "storefront/checkout.py"
LEGACY_PATH = "warehouse/legacy.go"


def _run(
    command: list[str],
    *,
    cwd: Path,
    environment: dict[str, str],
    timeout: int = 180,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=cwd,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
    )
    if result.returncode:
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{shlex.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _git(repository: Path, environment: dict[str, str], *arguments: str) -> str:
    return _run(
        ["git", "-C", str(repository), *arguments],
        cwd=repository.parent,
        environment=environment,
    ).stdout.removesuffix("\n")


def _write(repository: Path, relative_path: str, contents: str) -> None:
    path = repository / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents, encoding="utf-8")


def _commit(repository: Path, environment: dict[str, str], message: str) -> str:
    _git(repository, environment, "add", "--all")
    _git(repository, environment, "commit", "--quiet", "-m", message)
    return _git(repository, environment, "rev-parse", "HEAD")


def _tree_snapshot(
    repository: Path, paths: Iterable[Path]
) -> tuple[tuple[str, str], ...]:
    snapshot = []
    for path in sorted(paths):
        relative = path.relative_to(repository).as_posix()
        if path.is_symlink():
            snapshot.append((relative, f"symlink:{os.readlink(path)}"))
        elif path.is_file():
            snapshot.append((relative, hashlib.sha256(path.read_bytes()).hexdigest()))
    return tuple(snapshot)


def _git_state(
    repository: Path,
    environment: dict[str, str],
    *,
    smoke_root: Path | None = None,
) -> tuple[object, ...]:
    git_directory = Path(
        _git(repository, environment, "rev-parse", "--absolute-git-dir")
    )
    pathspec = ["--", "."]
    if smoke_root is None:
        paths = (
            path
            for path in repository.rglob("*")
            if ".git" not in path.relative_to(repository).parts
        )
    else:
        if smoke_root.is_relative_to(repository):
            relative = smoke_root.relative_to(repository).as_posix()
            pathspec.append(f":(exclude,literal){relative}")
        tracked = _git(repository, environment, "ls-files", "--cached", "-z", *pathspec)
        paths = (repository / path for path in tracked.split("\0") if path)
    return (
        _git(repository, environment, "branch", "--show-current"),
        _git(repository, environment, "rev-parse", "HEAD"),
        _git(
            repository, environment, "for-each-ref", "--format=%(refname) %(objectname)"
        ),
        _git(
            repository,
            environment,
            "status",
            "--porcelain=v1",
            "--untracked-files=all",
            *pathspec,
        ),
        hashlib.sha256((git_directory / "index").read_bytes()).hexdigest(),
        _tree_snapshot(repository, paths),
    )


def _run_cli_read_only(
    command: list[str],
    *,
    cwd: Path,
    environment: dict[str, str],
    fixture: Path,
) -> subprocess.CompletedProcess[str]:
    invocation_cwd = Path.cwd()
    workspace_before = _git_state(REPOSITORY, environment, smoke_root=cwd)
    fixture_before = _git_state(fixture, environment)
    result = _run(command, cwd=cwd, environment=environment)
    workspace_after = _git_state(REPOSITORY, environment, smoke_root=cwd)
    fixture_after = _git_state(fixture, environment)
    if Path.cwd() != invocation_cwd:
        raise AssertionError(
            f"CLI 执行改变了调用方工作目录：{invocation_cwd} -> {Path.cwd()}"
        )
    if workspace_after != workspace_before:
        raise AssertionError(
            "CLI 执行改变了真实工作区仓库状态："
            f"{workspace_before!r} -> {workspace_after!r}"
        )
    if fixture_after != fixture_before:
        raise AssertionError(
            f"CLI 执行改变了临时 Git 仓库状态：{fixture_before!r} -> {fixture_after!r}"
        )
    return result


def _source_line(
    repository: Path,
    revision: str,
    relative_path: str,
    needle: str,
    environment: dict[str, str],
) -> int:
    source = _git(repository, environment, "show", f"{revision}:{relative_path}")
    matches = [
        number
        for number, line in enumerate(source.splitlines(), start=1)
        if needle in line
    ]
    if len(matches) != 1:
        raise AssertionError(
            f"{revision}:{relative_path} 中应有一行包含 {needle!r}，实际为 {matches!r}"
        )
    return matches[0]


def _markdown_sections(markdown: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    current_title: str | None = None
    current_lines: list[str] = []
    for line in markdown.splitlines():
        heading = re.match(r"^##\s+(.+?)\s*$", line)
        if heading:
            if current_title is not None:
                sections.append((current_title, "\n".join(current_lines)))
            current_title = heading.group(1)
            current_lines = []
        elif current_title is not None:
            current_lines.append(line)
    if current_title is not None:
        sections.append((current_title, "\n".join(current_lines)))
    return sections


def _report_section(markdown: str, label: str, expected_count: int) -> list[str]:
    matches = [
        (title, content)
        for title, content in _markdown_sections(markdown)
        if title.startswith(label)
    ]
    title = f"{label}（{expected_count}）"
    if len(matches) != 1 or matches[0][0] != title:
        raise AssertionError(f"Markdown 中应有唯一的 {title!r} 章节：\n{markdown}")
    return [line for line in matches[0][1].splitlines() if line.strip()]


def _assert_change_report(
    markdown_path: Path,
    *,
    expected_added: tuple[str, int] | None,
    expected_removed: tuple[str, int] | None,
    unanalyzed_revisions: tuple[str, ...],
) -> None:
    markdown = markdown_path.read_text(encoding="utf-8")
    for label, expected in (
        ("新增依赖边", expected_added),
        ("移除依赖边", expected_removed),
    ):
        section = _report_section(markdown, label, int(expected is not None))
        if expected is None:
            expected_lines = ["- 无。"]
        else:
            target, line = expected
            target_path = target.replace(".", "/") + ".py"
            expected_lines = [
                (
                    f"- `storefront.orders`（`{ORDERS_PATH}`） → "
                    f"`{target}`（`{target_path}`）；类型：import"
                ),
                f"  - 证据：`{ORDERS_PATH}:{line}`",
            ]
        if section != expected_lines:
            raise AssertionError(
                f"{label}应包含 {expected_lines!r}，实际为 {section!r}：\n{markdown}"
            )

    expected_unanalyzed = []
    for revision in unanalyzed_revisions:
        expected_unanalyzed.extend(
            (
                re.escape(f"- `{revision}`：`{CHECKOUT_PATH}` — parse_error: ")
                + r"\S.*",
                re.escape(
                    f"- `{revision}`：`{LEGACY_PATH}` — unsupported_language: .go"
                ),
            )
        )
    section = _report_section(markdown, "未分析文件", len(expected_unanalyzed))
    if len(section) != len(expected_unanalyzed) or any(
        re.fullmatch(pattern, line) is None
        for pattern, line in zip(expected_unanalyzed, section)
    ):
        raise AssertionError(f"未分析文件的版本、路径或原因不符合预期：\n{markdown}")


def _make_fixture(
    fixture: Path, environment: dict[str, str]
) -> tuple[str, str, str, str]:
    fixture.mkdir()
    _git(fixture, environment, "init", "--quiet", "--template=")
    _git(fixture, environment, "config", "user.name", "Atlas Smoke Test")
    _git(
        fixture,
        environment,
        "config",
        "user.email",
        "atlas-smoke@example.invalid",
    )
    _git(fixture, environment, "config", "commit.gpgsign", "false")

    _write(fixture, "storefront/__init__.py", "")
    _write(fixture, "storefront/catalog.py", "def get_item():\n    return None\n")
    _write(fixture, "storefront/tax.py", "def calculate_tax():\n    return 0\n")
    _write(fixture, "warehouse/__init__.py", "")
    _write(
        fixture,
        "warehouse/inventory.py",
        "def reserve_stock():\n    return True\n",
    )
    _write(
        fixture,
        ORDERS_PATH,
        "import storefront.catalog\nfrom storefront.tax import calculate_tax\n",
    )
    _write(fixture, CHECKOUT_PATH, "import storefront.catalog\n")
    base = _commit(fixture, environment, "建立基础依赖")
    _git(fixture, environment, "branch", "-M", "main")

    _write(
        fixture,
        ORDERS_PATH,
        "import storefront.catalog\n"
        "from storefront.tax import calculate_tax\n"
        "from warehouse.inventory import reserve_stock\n",
    )
    addition = _commit(fixture, environment, "添加库存依赖")

    _write(
        fixture,
        ORDERS_PATH,
        "import storefront.catalog\nfrom warehouse.inventory import reserve_stock\n",
    )
    _write(fixture, CHECKOUT_PATH, "def checkout(:\n    pass\n")
    _write(fixture, LEGACY_PATH, "package warehouse\n")
    removal = _commit(fixture, environment, "移除税务依赖并加入无法分析的源码")

    _write(
        fixture,
        ORDERS_PATH,
        "# from storefront.tax import calculate_tax\n"
        "import storefront.catalog\n"
        "from warehouse.inventory import reserve_stock\n",
    )
    comments_only = _commit(fixture, environment, "只调整注释")

    if len({base, addition, removal, comments_only}) != 4:
        raise AssertionError("临时仓库必须包含四个不同的真实 Git 提交")
    if _git(fixture, environment, "branch", "--show-current") != "main":
        raise AssertionError("临时 fixture 应保持在 main 分支")
    if _git(fixture, environment, "status", "--porcelain"):
        raise AssertionError("临时 fixture 在验收前必须保持干净")
    return base, addition, removal, comments_only


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir())).resolve()
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-revision-dependency-diff-", dir=temporary_root
    ) as temporary:
        root = Path(temporary)
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        environment.pop("PYTHONHOME", None)
        environment["PYTHONNOUSERSITE"] = "1"
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["GIT_CONFIG_NOSYSTEM"] = "1"
        environment["GIT_OPTIONAL_LOCKS"] = "0"
        environment.setdefault("UV_CACHE_DIR", str(root / "uv-cache"))
        environment["PIP_CACHE_DIR"] = str(root / "pip-cache")
        for variable in ("TMPDIR", "TEMP", "TMP"):
            environment[variable] = str(root)

        distribution = root / "distribution"
        _run(
            ["uv", "build", "--out-dir", str(distribution)],
            cwd=REPOSITORY,
            environment=environment,
        )
        wheels = sorted(distribution.glob("codebase_atlas-*.whl"))
        if len(wheels) != 1:
            raise AssertionError(f"预期构建一个 wheel，实际找到：{wheels!r}")

        virtual_environment = root / "venv"
        _run(
            [sys.executable, "-m", "venv", str(virtual_environment)],
            cwd=root,
            environment=environment,
        )
        scripts = virtual_environment / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        cli = scripts / ("codebase-atlas.exe" if os.name == "nt" else "codebase-atlas")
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
            cwd=root,
            environment=environment,
        )
        if not cli.is_file():
            raise AssertionError(f"安装后没有生成正式 CLI 入口：{cli}")

        fixture = root / "revision fixture"
        base, _, removal, comments_only = _make_fixture(fixture, environment)
        added_line = _source_line(
            fixture,
            comments_only,
            ORDERS_PATH,
            "from warehouse.inventory import reserve_stock",
            environment,
        )
        removed_line = _source_line(
            fixture,
            base,
            ORDERS_PATH,
            "from storefront.tax import calculate_tax",
            environment,
        )
        if (added_line, removed_line) != (3, 2):
            raise AssertionError(
                f"fixture 源码证据行不符合预期：新增 {added_line}，移除 {removed_line}"
            )

        first_report = root / "base-to-head.md"
        first_command = [
            str(cli),
            "revision-dependency-diff",
            "--repo",
            str(fixture),
            "--base",
            base,
            "--head",
            comments_only,
            "--format",
            "markdown",
            "--out",
            str(first_report),
        ]
        first_result = _run_cli_read_only(
            first_command,
            cwd=root,
            environment=environment,
            fixture=fixture,
        )
        if not first_report.is_file():
            raise AssertionError(f"CLI 没有生成 Markdown 报告：{first_report}")
        if "已写入依赖边差异报告" not in first_result.stdout:
            raise AssertionError(
                f"CLI 未确认 Markdown 报告写入：\n{first_result.stdout}"
            )
        _assert_change_report(
            first_report,
            expected_added=("warehouse.inventory", added_line),
            expected_removed=("storefront.tax", removed_line),
            unanalyzed_revisions=("head",),
        )

        comment_report = root / "comment-only.md"
        comment_command = [
            str(cli),
            "revision-dependency-diff",
            "--repo",
            str(fixture),
            "--base",
            removal,
            "--head",
            comments_only,
            "--format",
            "markdown",
            "--out",
            str(comment_report),
        ]
        _run_cli_read_only(
            comment_command,
            cwd=root,
            environment=environment,
            fixture=fixture,
        )
        if not comment_report.is_file():
            raise AssertionError(f"CLI 没有生成 Markdown 报告：{comment_report}")
        _assert_change_report(
            comment_report,
            expected_added=None,
            expected_removed=None,
            unanalyzed_revisions=("base", "head"),
        )

    print(
        "依赖边差异冒烟通过：已安装正式 CLI 准确报告新增/移除边、源码行和未分析文件，"
        "并忽略仅注释变化及无法确定的移除边。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
