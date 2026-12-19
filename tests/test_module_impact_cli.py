from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _create_project(root: Path) -> None:
    package = root / "app"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "target.py").write_text(
        "def fetch(item_id):\n    return item_id\n", encoding="utf-8"
    )
    (package / "importer.py").write_text("import app.target\n", encoding="utf-8")
    (package / "caller.py").write_text(
        "from app.target import fetch\n"
        "\n"
        "def handle(item_id):\n"
        "    return fetch(item_id)\n",
        encoding="utf-8",
    )
    (package / "lonely.py").write_text(
        "def standalone():\n    return None\n", encoding="utf-8"
    )


def _run(project: Path, module: str, *options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "module-impact",
            str(project),
            module,
            *options,
        ],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=False,
    )


def test_module_impact_accepts_module_id_and_file_path_with_direct_locations(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)

    by_path = _run(project, "./app\\target.py")
    by_id = _run(project, "app.target")

    assert by_path.returncode == 0, by_path.stderr
    assert by_id.returncode == 0, by_id.stderr
    assert "app.target" in by_path.stdout
    assert "app.target" in by_id.stdout
    assert "app.importer" in by_path.stdout
    assert "app.caller" in by_path.stdout
    assert "app/importer.py:1" in by_path.stdout
    assert "app/caller.py:1" in by_path.stdout
    assert "app/caller.py:4" in by_path.stdout


def test_module_impact_writes_markdown_and_reports_empty_dependents(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)
    output = tmp_path / "reports" / "module-impact.md"

    markdown_result = _run(
        project, "app.target", "--format", "markdown", "--out", str(output)
    )
    assert markdown_result.returncode == 0, markdown_result.stderr
    markdown = output.read_text(encoding="utf-8")
    assert markdown.startswith("# ")
    assert "app.target" in markdown
    assert "app.caller" in markdown
    assert "app/caller.py:4" in markdown

    empty_result = _run(project, "app.lonely")
    assert empty_result.returncode == 0, empty_result.stderr
    assert "app.lonely" in empty_result.stdout
    assert "app.importer" not in empty_result.stdout
    assert "app.caller" not in empty_result.stdout
    assert any(marker in empty_result.stdout for marker in ("暂无", "没有", "无已解析"))


def test_module_impact_missing_selector_suggests_indexed_module(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _create_project(project)

    result = _run(project, "app.targt")

    assert result.returncode != 0
    assert "app.targt" in result.stderr
    assert "app.target" in result.stderr
    assert "module id" in result.stderr
    assert "项目相对路径" in result.stderr


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _init_change_project(root: Path) -> Path:
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "Atlas Fixture")
    _git(root, "config", "user.email", "fixture@example.invalid")
    (root / ".gitignore").write_text(".atlas/\n", encoding="utf-8")
    package = root / "app"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "core.py").write_text(
        "def core(value):\n    return value + 1\n", encoding="utf-8"
    )
    (package / "middle.py").write_text(
        "from app.core import core\n\ndef middle(value):\n    return core(value)\n",
        encoding="utf-8",
    )
    (package / "outer.py").write_text(
        "from app.middle import middle\n\n"
        "def outer(value):\n    return middle(value)\n",
        encoding="utf-8",
    )
    (package / "unrelated.py").write_text(
        "def unrelated():\n    return None\n", encoding="utf-8"
    )
    _commit(root, "建立下游模块依赖链")
    return root


def _commit(repository: Path, message: str) -> None:
    _git(repository, "add", "--all")
    _git(repository, "commit", "-qm", message)


def _run_change_module_impact(
    *arguments: str,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "atlas", "change-module-impact", *arguments],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=False,
    )


def _scan(project: Path, atlas: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "scan",
            str(project),
            "--out",
            str(atlas),
        ],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_change_module_impact_requires_repository_and_change_source(
    tmp_path: Path,
) -> None:
    missing_repo = _run_change_module_impact("--working-tree")
    assert missing_repo.returncode != 0
    assert "--repo" in missing_repo.stderr

    project = _init_change_project(tmp_path / "project")
    missing_source = _run_change_module_impact("--repo", str(project))
    assert missing_source.returncode != 0
    assert "必须指定 --file、--working-tree" in missing_source.stderr
    assert "--base 和 --head" in missing_source.stderr


def test_change_module_impact_repeated_files_use_default_atlas_and_show_transitive_path(
    tmp_path: Path,
) -> None:
    project = _init_change_project(tmp_path / "project")
    _scan(project, project / ".atlas")

    result = _run_change_module_impact(
        "--repo",
        str(project),
        "--file",
        "app/core.py",
        "--file",
        "app/unrelated.py",
    )

    assert result.returncode == 0, result.stderr
    assert "app/core.py" in result.stdout
    assert "app/unrelated.py" in result.stdout
    assert "app.middle" in result.stdout
    assert "app.outer" in result.stdout
    assert "app.outer → app.middle → app.core" in result.stdout


def test_change_module_impact_accepts_indexed_module_id_selector(
    tmp_path: Path,
) -> None:
    project = _init_change_project(tmp_path / "project")
    _scan(project, project / ".atlas")

    result = _run_change_module_impact(
        "--repo",
        str(project),
        "--file",
        "app.core",
    )

    assert result.returncode == 0, result.stderr
    assert "app.core" in result.stdout
    assert "app.middle" in result.stdout
    assert "app.outer" in result.stdout
    assert "app.outer → app.middle → app.core" in result.stdout


def test_change_module_impact_accepts_deleted_indexed_file_path(
    tmp_path: Path,
) -> None:
    project = _init_change_project(tmp_path / "project")
    _scan(project, project / ".atlas")
    (project / "app" / "core.py").unlink()

    result = _run_change_module_impact(
        "--repo",
        str(project),
        "--file",
        "app/core.py",
    )

    assert result.returncode == 0, result.stderr
    assert "app/core.py" in result.stdout
    assert "app.core" in result.stdout
    assert "app.middle" in result.stdout
    assert "app.outer" in result.stdout


def test_change_module_impact_working_tree_uses_default_atlas(
    tmp_path: Path,
) -> None:
    project = _init_change_project(tmp_path / "project")
    _scan(project, project / ".atlas")
    core = project / "app" / "core.py"
    core.write_text("def core(value):\n    return value + 2\n", encoding="utf-8")
    _git(project, "add", "app/core.py")
    middle = project / "app" / "middle.py"
    middle.write_text(middle.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    (project / "app" / "new.py").write_text("value = 1\n", encoding="utf-8")

    result = _run_change_module_impact("--repo", str(project), "--working-tree")

    assert result.returncode == 0, result.stderr
    assert "app/core.py" in result.stdout
    assert "app/middle.py" in result.stdout
    assert "app/new.py" in result.stdout
    assert "app.middle" in result.stdout
    assert "app.outer" in result.stdout
    assert "app.outer → app.middle → app.core" in result.stdout


def test_change_module_impact_base_head_accepts_index_file_and_writes_markdown(
    tmp_path: Path,
) -> None:
    project = _init_change_project(tmp_path / "project")
    base = _git(project, "rev-parse", "HEAD")
    atlas = tmp_path / "custom-atlas"
    _scan(project, atlas)
    core = project / "app" / "core.py"
    core.write_text("def core(value):\n    return value + 3\n", encoding="utf-8")
    _commit(project, "修改核心模块")
    head = _git(project, "rev-parse", "HEAD")
    output = tmp_path / "reports" / "module-impact.md"

    result = _run_change_module_impact(
        "--repo",
        str(project),
        "--base",
        base,
        "--head",
        head,
        "--atlas",
        str(atlas / "index.json"),
        "--format",
        "markdown",
        "--out",
        str(output),
    )

    assert result.returncode == 0, result.stderr
    markdown = output.read_text(encoding="utf-8")
    assert markdown.startswith("# 模块变更影响")
    assert "app/core.py" in markdown
    assert "app.middle" in markdown
    assert "app.outer" in markdown
    assert "`app.outer` → `app.middle` → `app.core`" in markdown


def test_change_module_impact_rejects_unresolved_refs_and_option_injection(
    tmp_path: Path,
) -> None:
    project = _init_change_project(tmp_path / "project")
    _scan(project, project / ".atlas")
    valid = _git(project, "rev-parse", "HEAD")
    injected_output = tmp_path / "unexpected-git-output"

    for label, arguments, invalid_ref in (
        (
            "base",
            ("--base", "missing-base-ref", "--head", valid),
            "missing-base-ref",
        ),
        (
            "head",
            ("--base", valid, "--head", "missing-head-ref"),
            "missing-head-ref",
        ),
        (
            "base",
            (f"--base=--output={injected_output}", "--head", valid),
            f"--output={injected_output}",
        ),
    ):
        result = _run_change_module_impact(
            "--repo",
            str(project),
            *arguments,
        )

        assert result.returncode == 2
        assert f"无法解析 {label} 修订" in result.stderr
        assert invalid_ref in result.stderr

    assert not injected_output.exists()


def test_change_module_impact_json_includes_modules_and_complete_paths(
    tmp_path: Path,
) -> None:
    project = _init_change_project(tmp_path / "project")
    _scan(project, project / ".atlas")

    result = _run_change_module_impact(
        "--repo",
        str(project),
        "--file",
        "app/core.py",
        "--format",
        "json",
    )

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["changed_files"] == ["app/core.py"]
    assert {module["id"] for module in report["changed_modules"]} == {"app.core"}

    impacts_by_module = {impact["module"]["id"]: impact for impact in report["impacts"]}
    assert {"app.middle", "app.outer"} <= impacts_by_module.keys()
    assert impacts_by_module["app.middle"]["changed_module"] == "app.core"
    assert impacts_by_module["app.middle"]["path"] == ["app.middle", "app.core"]
    assert impacts_by_module["app.outer"]["changed_module"] == "app.core"
    assert impacts_by_module["app.outer"]["path"] == [
        "app.outer",
        "app.middle",
        "app.core",
    ]


def test_change_module_impact_counts_unique_downstream_modules(tmp_path: Path) -> None:
    project = _init_change_project(tmp_path / "project")
    _scan(project, project / ".atlas")

    for report_format in ("text", "markdown"):
        result = _run_change_module_impact(
            "--repo",
            str(project),
            "--file",
            "app/core.py",
            "--file",
            "app/middle.py",
            "--format",
            report_format,
        )

        assert result.returncode == 0, result.stderr
        assert "受影响下游模块（2）" in result.stdout
        paths = result.stdout.replace("`", "")
        assert "app.outer → app.middle → app.core" in paths
        assert "依赖路径：app.outer → app.middle\n" in paths


def test_change_module_impact_reports_clean_working_tree(tmp_path: Path) -> None:
    project = _init_change_project(tmp_path / "project")
    _scan(project, project / ".atlas")

    for report_format in ("text", "markdown"):
        result = _run_change_module_impact(
            "--repo", str(project), "--working-tree", "--format", report_format
        )

        assert result.returncode == 0, result.stderr
        assert "未检测到变更文件。" in result.stdout
        assert "受影响下游模块（0）" in result.stdout


def test_change_module_impact_reports_unmatched_files_and_no_impact(
    tmp_path: Path,
) -> None:
    project = _init_change_project(tmp_path / "project")
    _scan(project, project / ".atlas")
    (project / "app" / "not_indexed.py").write_text("value = 1\n", encoding="utf-8")

    unmatched = _run_change_module_impact(
        "--repo", str(project), "--file", "app/not_indexed.py"
    )
    assert unmatched.returncode == 0, unmatched.stderr
    assert "未匹配文件" in unmatched.stdout
    assert "app/not_indexed.py" in unmatched.stdout

    no_impact = _run_change_module_impact(
        "--repo", str(project), "--file", "app/unrelated.py"
    )
    assert no_impact.returncode == 0, no_impact.stderr
    assert "app.unrelated" in no_impact.stdout
    assert "未发现依赖变更模块的下游模块" in no_impact.stdout


def test_change_module_impact_rejects_nonexistent_explicit_file(
    tmp_path: Path,
) -> None:
    project = _init_change_project(tmp_path / "project")
    _scan(project, project / ".atlas")

    result = _run_change_module_impact(
        "--repo",
        str(project),
        "--file",
        "app/missing.py",
    )

    assert result.returncode != 0
    assert "app/missing.py" in result.stderr
    assert "文件不存在" in result.stderr


def test_change_module_impact_rejects_file_outside_repository(
    tmp_path: Path,
) -> None:
    project = _init_change_project(tmp_path / "project")
    _scan(project, project / ".atlas")
    outside = tmp_path / "outside.py"
    outside.write_text("value = 1\n", encoding="utf-8")

    result = _run_change_module_impact(
        "--repo",
        str(project),
        "--file",
        str(outside),
    )

    assert result.returncode != 0
    assert str(outside) in result.stderr
    assert "仓库" in result.stderr
    assert any(marker in result.stderr for marker in ("范围", "内", "外"))


def test_change_module_impact_missing_index_prompts_for_scan(
    tmp_path: Path,
) -> None:
    project = _init_change_project(tmp_path / "project")
    missing_index = tmp_path / "missing-atlas"

    result = _run_change_module_impact(
        "--repo",
        str(project),
        "--file",
        "app/core.py",
        "--atlas",
        str(missing_index),
    )

    assert result.returncode != 0
    assert "索引文件不存在" in result.stderr
    assert "请先运行 scan 命令" in result.stderr
