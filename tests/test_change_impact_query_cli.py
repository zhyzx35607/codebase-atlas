from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from codebase_atlas.indexer import scan

_REPOSITORY = Path(__file__).resolve().parents[1]


def _query_project(tmp_path: Path) -> tuple[Path, Path]:
    project = tmp_path / "sample_project"
    package = project / "app"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "core.py").write_text(
        "def normalize_name(value):\n    return value.strip().lower()\n",
        encoding="utf-8",
    )
    (package / "service.py").write_text(
        "from app.core import normalize_name\n"
        "\n"
        "def prepare(value):\n"
        "    return normalize_name(value)\n",
        encoding="utf-8",
    )
    (package / "api.py").write_text(
        "from app.service import prepare\n"
        "\n"
        "def endpoint(value):\n"
        "    return prepare(value)\n",
        encoding="utf-8",
    )
    (package / "orphan.py").write_text(
        "def standalone():\n    return None\n", encoding="utf-8"
    )
    atlas = tmp_path / "custom_atlas"
    scan(project, atlas)
    return project, atlas


def _duplicate_path_project(tmp_path: Path) -> tuple[Path, Path]:
    project = tmp_path / "duplicate_path_project"
    for package in ("admin", "shop"):
        package_path = project / "app" / package
        package_path.mkdir(parents=True)
        (package_path / "__init__.py").write_text("", encoding="utf-8")
        (package_path / "service.py").write_text(
            "def calculate(value):\n"
            f"    return value + {1 if package == 'admin' else 2}\n",
            encoding="utf-8",
        )
        (package_path / "api.py").write_text(
            f"from app.{package}.service import calculate\n"
            "\n"
            "def endpoint(value):\n"
            "    return calculate(value)\n",
            encoding="utf-8",
        )
    (project / "app" / "__init__.py").write_text("", encoding="utf-8")
    atlas = tmp_path / "duplicate_path_atlas"
    scan(project, atlas)
    return project, atlas


def _subdirectory_project(tmp_path: Path) -> tuple[Path, Path]:
    project = tmp_path / "subdirectory_project"
    source = project / "src"
    source.mkdir(parents=True)
    (source / "__init__.py").write_text("", encoding="utf-8")
    (source / "core.py").write_text(
        "def normalize_name(value):\n    return value.strip().lower()\n",
        encoding="utf-8",
    )
    (source / "service.py").write_text(
        "from core import normalize_name\n"
        "\n"
        "def prepare(value):\n"
        "    return normalize_name(value)\n",
        encoding="utf-8",
    )
    (source / "api.py").write_text(
        "from service import prepare\n"
        "\n"
        "def endpoint(value):\n"
        "    return prepare(value)\n",
        encoding="utf-8",
    )
    atlas = project / ".atlas"
    scan(project, atlas)
    _init_repository(project)
    return project, atlas


def _run_query(
    *arguments: str, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    pythonpath = [str(_REPOSITORY)]
    if environment.get("PYTHONPATH"):
        pythonpath.append(environment["PYTHONPATH"])
    environment["PYTHONPATH"] = os.pathsep.join(pythonpath)
    return subprocess.run(
        [sys.executable, "-m", "atlas", "change-impact-query", *arguments],
        cwd=_REPOSITORY if cwd is None else cwd,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def _init_repository(repository: Path) -> None:
    _git(repository, "init", "-q")
    _git(repository, "config", "user.name", "Atlas Fixture")
    _git(repository, "config", "user.email", "fixture@example.invalid")
    _git(repository, "add", ".")
    _git(repository, "commit", "-qm", "initial")


def test_file_query_lists_direct_callers_and_affected_modules(tmp_path: Path) -> None:
    project, atlas = _query_project(tmp_path)

    result = _run_query(
        "--repo",
        str(project),
        "--file",
        "app/core.py",
        "--atlas",
        str(atlas),
    )

    assert result.returncode == 0, result.stderr
    assert "app/core.py" in result.stdout
    assert "app.service.prepare" in result.stdout
    assert "app/service.py:4" in result.stdout
    assert "app.service" in result.stdout
    assert "app.api" in result.stdout


def test_repeated_file_query_json_aggregates_reports_and_unavailable_paths(
    tmp_path: Path,
) -> None:
    project, atlas = _query_project(tmp_path)

    result = _run_query(
        "--repo",
        str(project),
        "--file",
        "app/core.py",
        "--file",
        "app/missing.py",
        "--format",
        "json",
        "--atlas",
        str(atlas),
    )

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["mode"] == "file"
    assert len(payload["reports"]) == 1
    assert payload["reports"][0]["target_file"] == "app/core.py"
    assert payload["unavailable"] == [
        {
            "path": "app/missing.py",
            "message": (
                "该文件未收录于现有 Atlas 索引，无法分析：app/missing.py。"
                "请先运行 scan 更新索引后重试。"
            ),
        }
    ]


def test_json_stdout_and_markdown_export_are_independent(tmp_path: Path) -> None:
    project, atlas = _query_project(tmp_path)
    markdown_path = tmp_path / "reports" / "change-impact.md"

    result = _run_query(
        "--repo",
        str(project),
        "--file",
        "app/core.py",
        "--format",
        "json",
        "--atlas",
        str(atlas),
        "--markdown",
        str(markdown_path),
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["reports"][0]["target_file"] == "app/core.py"
    assert "已写入 Markdown 报告" in result.stderr
    assert "已写入 Markdown 报告" not in result.stdout
    assert markdown_path.read_text(encoding="utf-8").startswith(
        "# 变更影响：app/core.py"
    )


@pytest.mark.parametrize("absolute_path", [False, True], ids=["relative", "absolute"])
def test_file_query_aggregates_symbols_and_distinguishes_transitive_dependents(
    tmp_path: Path, absolute_path: bool
) -> None:
    project = tmp_path / "multi_symbol_project"
    package = project / "app"
    package.mkdir(parents=True)
    sources = {
        "__init__.py": "",
        "core.py": (
            "def normalize_name(value):\n"
            "    return value.strip().lower()\n"
            "\n"
            "def normalize_email(value):\n"
            "    return value.strip().casefold()\n"
        ),
        "name_service.py": (
            "from app.core import normalize_name\n"
            "\n"
            "def prepare_name(value):\n"
            "    return normalize_name(value)\n"
        ),
        "email_service.py": (
            "from app.core import normalize_email\n"
            "\n"
            "def prepare_email(value):\n"
            "    return normalize_email(value)\n"
        ),
        "api.py": (
            "from app.name_service import prepare_name\n"
            "\n"
            "def endpoint(value):\n"
            "    return prepare_name(value)\n"
        ),
        "orphan.py": "def standalone():\n    return None\n",
    }
    for filename, source in sources.items():
        (package / filename).write_text(source, encoding="utf-8")
    atlas = tmp_path / "multi_symbol_atlas"
    scan(project, atlas)
    file_query = str(package / "core.py") if absolute_path else "app/core.py"

    result = _run_query(
        "--repo",
        str(project),
        "--file",
        file_query,
        "--atlas",
        str(atlas),
    )

    assert result.returncode == 0, result.stderr
    assert "变更影响查询：app/core.py" in result.stdout
    assert "目标文件：app/core.py" in result.stdout
    assert "目标符号（2）" in result.stdout
    assert "app.core.normalize_name（app/core.py:1）" in result.stdout
    assert "app.core.normalize_email（app/core.py:4）" in result.stdout
    assert "直接调用方（2）" in result.stdout
    assert "app.name_service.prepare_name（app/name_service.py:4）" in result.stdout
    assert "app.email_service.prepare_email（app/email_service.py:4）" in result.stdout
    assert "受影响模块（3）" in result.stdout
    assert "app.name_service（app/name_service.py；直接调用方）" in result.stdout
    assert "app.email_service（app/email_service.py；直接调用方）" in result.stdout
    assert "app.api（app/api.py；传递依赖）" in result.stdout
    assert "app.api.endpoint" not in result.stdout
    assert "app.orphan" not in result.stdout
    assert "app/orphan.py" not in result.stdout


def test_file_query_keeps_duplicate_filenames_isolated(tmp_path: Path) -> None:
    project, atlas = _duplicate_path_project(tmp_path)

    result = _run_query(
        "--repo",
        str(project),
        "--file",
        "app/admin/service.py",
        "--atlas",
        str(atlas),
    )

    assert result.returncode == 0, result.stderr
    assert "app/admin/service.py" in result.stdout
    assert "app.admin.api.endpoint" in result.stdout
    assert "app/shop/service.py" not in result.stdout
    assert "app.shop.api" not in result.stdout


def test_file_and_working_tree_queries_from_repository_subdirectory(
    tmp_path: Path,
) -> None:
    project, _ = _subdirectory_project(tmp_path)
    source_directory = project / "src"

    file_result = _run_query(
        "--repo",
        "..",
        "--file",
        "src/service.py",
        cwd=source_directory,
    )

    assert file_result.returncode == 0, file_result.stderr
    assert "src/service.py" in file_result.stdout
    assert "api.endpoint" in file_result.stdout

    service = source_directory / "service.py"
    service.write_text(
        "from core import normalize_name\n"
        "\n"
        "def prepare(value):\n"
        "    return normalize_name(value.strip())\n",
        encoding="utf-8",
    )
    working_tree_result = _run_query(
        "--repo",
        "..",
        "--working-tree",
        cwd=source_directory,
    )

    assert working_tree_result.returncode == 0, working_tree_result.stderr
    assert "变更影响查询：src/service.py" in working_tree_result.stdout
    assert "api.endpoint" in working_tree_result.stdout


def test_symbol_query_writes_markdown_report(tmp_path: Path) -> None:
    project, atlas = _query_project(tmp_path)
    markdown_path = tmp_path / "reports" / "change-impact.md"

    result = _run_query(
        "--repo",
        str(project),
        "--symbol",
        "normalize_name",
        "--atlas",
        str(atlas),
        "--markdown",
        str(markdown_path),
    )

    assert result.returncode == 0, result.stderr
    assert "normalize_name" in result.stdout
    assert "app.service.prepare" in result.stdout
    markdown = markdown_path.read_text(encoding="utf-8")
    assert markdown.startswith("# ")
    assert "normalize_name" in markdown
    assert "app/service.py:4" in markdown
    assert "app.api" in markdown


def test_file_query_reports_when_there_are_no_callers(tmp_path: Path) -> None:
    project, atlas = _query_project(tmp_path)

    result = _run_query(
        "--repo",
        str(project),
        "--file",
        "app/orphan.py",
        "--atlas",
        str(atlas),
    )

    assert result.returncode == 0, result.stderr
    assert "app/orphan.py" in result.stdout
    assert "调用" in result.stdout
    assert any(
        message in result.stdout
        for message in ("暂无", "没有", "未发现", "未找到", "无")
    )


def test_working_tree_query_combines_tracked_changes_and_keeps_rename_paths(
    tmp_path: Path,
) -> None:
    project, atlas = _query_project(tmp_path)
    _init_repository(project)

    core = project / "app" / "core.py"
    core.write_text(
        "def normalize_name(value):\n    return value.strip().casefold()\n",
        encoding="utf-8",
    )
    _git(project, "add", "app/core.py")
    core.write_text(
        "def normalize_name(value):\n    return value.strip().upper()\n",
        encoding="utf-8",
    )
    service = project / "app" / "service.py"
    service.write_text(
        "from app.core import normalize_name\n\n"
        "def prepare(value):\n    return normalize_name(value.strip())\n",
        encoding="utf-8",
    )
    _git(project, "add", "app/service.py")
    _git(project, "mv", "app/api.py", "app/renamed_api.py")
    (project / "app" / "orphan.py").unlink()
    markdown_path = tmp_path / "working-tree.md"

    result = _run_query(
        "--repo",
        str(project),
        "--working-tree",
        "--atlas",
        str(atlas),
        "--markdown",
        str(markdown_path),
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.count("变更影响查询：app/core.py") == 1
    markdown = markdown_path.read_text(encoding="utf-8")

    def _text_report(path: str) -> str:
        marker = f"变更影响查询：{path}"
        start = result.stdout.index(marker)
        next_report = result.stdout.find("\n变更影响查询：", start + len(marker))
        return (
            result.stdout[start:]
            if next_report == -1
            else result.stdout[start:next_report]
        )

    def _markdown_report(path: str) -> str:
        marker = f"# 变更影响：{path}"
        start = markdown.index(marker)
        next_report = markdown.find("\n# 变更影响：", start + len(marker))
        return markdown[start:] if next_report == -1 else markdown[start:next_report]

    for path in (
        "app/core.py",
        "app/service.py",
        "app/api.py",
        "app/renamed_api.py",
        "app/orphan.py",
    ):
        assert path in result.stdout
        assert path in markdown
    assert "未收录于现有 Atlas 索引" in result.stdout

    core_report = _text_report("app/core.py")
    assert "app.service.prepare（app/service.py:4）" in core_report
    assert "app.service（app/service.py；直接调用方）" in core_report
    assert "app.api" in core_report
    assert "app.orphan" not in core_report

    orphan_report = _text_report("app/orphan.py")
    assert "app.orphan.standalone（app/orphan.py:1）" in orphan_report
    assert "直接调用方（0）" in orphan_report
    assert "暂无已静态解析的直接调用方。" in orphan_report

    api_report = _text_report("app/api.py")
    assert "app.api.endpoint（app/api.py:3）" in api_report

    renamed_report = _text_report("app/renamed_api.py")
    assert (
        "该文件未收录于现有 Atlas 索引，无法分析：app/renamed_api.py。"
        in renamed_report
    )
    assert "目标符号" not in renamed_report
    assert "app.renamed_api.endpoint" not in renamed_report

    core_markdown = _markdown_report("app/core.py")
    assert "`app.service.prepare`（`app/service.py:4`）" in core_markdown
    assert "`app.service`（`app/service.py`；直接调用方）" in core_markdown
    assert "app.orphan" not in core_markdown

    orphan_markdown = _markdown_report("app/orphan.py")
    assert "`app.orphan.standalone`（`app/orphan.py:1`）" in orphan_markdown
    assert "## 直接调用方（0）" in orphan_markdown
    assert "暂无已静态解析的直接调用方。" in orphan_markdown

    api_markdown = _markdown_report("app/api.py")
    assert "`app.api.endpoint`（`app/api.py:3`）" in api_markdown

    renamed_markdown = _markdown_report("app/renamed_api.py")
    assert (
        "该文件未收录于现有 Atlas 索引，无法分析：app/renamed_api.py。"
        in renamed_markdown
    )
    assert "目标符号" not in renamed_markdown
    assert "app.renamed_api.endpoint" not in renamed_markdown


def test_working_tree_query_reports_clean_and_non_git_repositories(
    tmp_path: Path,
) -> None:
    project, atlas = _query_project(tmp_path)
    _init_repository(project)

    clean = _run_query("--repo", str(project), "--working-tree", "--atlas", str(atlas))
    assert clean.returncode == 0, clean.stderr
    assert "当前工作区没有已跟踪文件的改动" in clean.stdout

    non_git = _run_query(
        "--repo",
        str(tmp_path),
        "--working-tree",
        "--atlas",
        str(atlas),
    )
    assert non_git.returncode == 2
    assert "请确认 --repo 指向 Git 仓库目录" in non_git.stderr
    assert "git init" in non_git.stderr


def test_clean_working_tree_json_has_empty_reports_and_message(tmp_path: Path) -> None:
    project, atlas = _query_project(tmp_path)
    _init_repository(project)

    result = _run_query(
        "--repo",
        str(project),
        "--working-tree",
        "--format",
        "json",
        "--atlas",
        str(atlas),
    )

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert json.loads(result.stdout) == {
        "mode": "working-tree",
        "reports": [],
        "unavailable": [],
        "message": "当前工作区没有已跟踪文件的改动。",
    }


def test_invalid_format_reports_argument_error_in_chinese(tmp_path: Path) -> None:
    project, _ = _query_project(tmp_path)

    result = _run_query(
        "--repo",
        str(project),
        "--file",
        "app/core.py",
        "--format",
        "yaml",
    )

    assert result.returncode == 2
    assert "错误：" in result.stderr
    assert "无效选项" in result.stderr
    assert "invalid choice" not in result.stderr
