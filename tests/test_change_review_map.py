from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

_REPOSITORY = Path(__file__).resolve().parents[1]


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _init_repository(path: Path) -> Path:
    path.mkdir()
    _git(path, "init", "-q")
    _git(path, "config", "user.name", "Atlas Fixture")
    _git(path, "config", "user.email", "fixture@example.invalid")
    return path


def _commit(repository: Path, message: str) -> None:
    _git(repository, "add", "--all")
    _git(repository, "commit", "-qm", message)


def _run_change_review_map(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "atlas", "change-review-map", *arguments],
        cwd=_REPOSITORY,
        check=False,
        capture_output=True,
        text=True,
    )


def test_change_review_map_uses_older_base_and_finds_baseline_caller(
    tmp_path: Path,
) -> None:
    repository = _init_repository(tmp_path / "project")
    source = repository / "src"
    source.mkdir()
    (source / "service.py").write_text(
        'def retiring_api():\n    return "old"\n\n'
        'def stable_api():\n    return "stable"\n',
        encoding="utf-8",
    )
    (source / "client.py").write_text(
        "from service import retiring_api\n\ndef run():\n    return retiring_api()\n",
        encoding="utf-8",
    )
    readme = repository / "README.md"
    readme.write_text("Initial revision.\n", encoding="utf-8")
    _commit(repository, "添加基准接口与调用方")
    base = _git(repository, "rev-parse", "HEAD")
    readme.write_text("A newer committed revision.\n", encoding="utf-8")
    _commit(repository, "更新说明文件")
    assert _git(repository, "rev-parse", "HEAD") != base

    (source / "service.py").write_text(
        'def stable_api():\n    return "stable"\n', encoding="utf-8"
    )
    (source / "new_feature.py").write_text(
        "def new_feature():\n    return True\n", encoding="utf-8"
    )
    _git(repository, "add", "src/service.py", "src/new_feature.py")

    result = _run_change_review_map(
        "--repo",
        str(repository),
        "--base",
        base,
        "--format",
        "json",
    )

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["base_revision"] == base
    assert {entry["path"] for entry in report["files"]} == {
        "README.md",
        "src/new_feature.py",
        "src/service.py",
    }
    addition = next(
        entry for entry in report["files"] if entry["path"] == "src/new_feature.py"
    )
    assert addition["status"] == "A"

    deleted_api = next(
        impact
        for impact in report["impacts"]
        if impact["symbol"]["name"] == "retiring_api"
        and impact["symbol"]["change"] == "deleted"
    )
    caller = next(
        caller for caller in deleted_api["callers"] if caller["path"] == "src/client.py"
    )
    assert caller["line"] == 4
    assert caller["snapshot"] == "base"


def test_change_review_map_reports_unsupported_and_unchanged_comparisons(
    tmp_path: Path,
) -> None:
    repository = _init_repository(tmp_path / "project")
    docs = repository / "docs"
    docs.mkdir()
    notes = docs / "notes.txt"
    notes.write_text("Original note.\n", encoding="utf-8")
    _commit(repository, "添加纯文本说明")
    notes.write_text("Updated note.\n", encoding="utf-8")

    changed = _run_change_review_map("--repo", str(repository), "--format", "json")

    assert changed.returncode == 0, changed.stderr
    report = json.loads(changed.stdout)
    (unsupported,) = report["files"]
    assert unsupported["path"] == "docs/notes.txt"
    assert unsupported["supported"] is False
    assert unsupported["symbols"] == []

    _git(repository, "restore", "docs/notes.txt")
    unchanged = _run_change_review_map("--repo", str(repository), "--format", "json")
    assert unchanged.returncode == 0, unchanged.stderr
    empty_report = json.loads(unchanged.stdout)
    assert empty_report["files"] == []
    assert empty_report["impacts"] == []

    markdown = _run_change_review_map("--repo", str(repository))
    assert markdown.returncode == 0, markdown.stderr
    assert "没有发现已跟踪文件的变更。" in markdown.stdout


def test_change_review_map_markdown_preserves_backticks_in_changed_source(
    tmp_path: Path,
) -> None:
    repository = _init_repository(tmp_path / "project")
    source = repository / "module.py"
    source.write_text('def value():\n    return "old"\n', encoding="utf-8")
    _commit(repository, "添加模块")
    source.write_text('def value():\n    return "a`b"\n', encoding="utf-8")

    result = _run_change_review_map("--repo", str(repository))

    assert result.returncode == 0, result.stderr
    assert '- + `module.py:2` ``    return "a`b"``' in result.stdout


def test_change_review_map_rejects_output_to_tracked_source_without_mutation(
    tmp_path: Path,
) -> None:
    repository = _init_repository(tmp_path / "project")
    source = repository / "src"
    source.mkdir()
    module = source / "module.py"
    module.write_text("def value():\n    return 1\n", encoding="utf-8")
    _commit(repository, "添加源码模块")

    module.write_text("def value():\n    return 2\n", encoding="utf-8")
    _git(repository, "add", "src/module.py")
    module.write_text("def value():\n    return 3\n", encoding="utf-8")
    source_bytes = module.read_bytes()
    status_before = _git(
        repository, "status", "--porcelain=v1", "--untracked-files=all"
    )
    index_before = _git(repository, "ls-files", "--stage")
    staged_diff_before = _git(repository, "diff", "--cached", "--binary")
    worktree_diff_before = _git(repository, "diff", "--binary")
    source_link = tmp_path / "source-output-link.py"
    source_link.symlink_to(module)

    for output_path in (module, source_link):
        result = _run_change_review_map(
            "--repo",
            str(repository),
            "--output",
            str(output_path),
        )

        assert result.returncode == 2
        assert "报告路径必须位于被分析仓库和 Git 元数据目录之外。" in result.stderr
        assert module.read_bytes() == source_bytes
        assert (
            _git(repository, "status", "--porcelain=v1", "--untracked-files=all")
            == status_before
        )
        assert _git(repository, "ls-files", "--stage") == index_before
        assert _git(repository, "diff", "--cached", "--binary") == staged_diff_before
        assert _git(repository, "diff", "--binary") == worktree_diff_before


def test_change_review_map_uses_literal_file_paths(tmp_path: Path) -> None:
    repository = _init_repository(tmp_path / "project")
    source = repository / "src"
    source.mkdir()
    special = source / "api[1].py"
    similar = source / "api1.py"
    special.write_text('def value():\n    return "special-old"\n', encoding="utf-8")
    similar.write_text('def value():\n    return "similar-old"\n', encoding="utf-8")
    _commit(repository, "添加方括号路径样例")

    special.write_text('def value():\n    return "special-new"\n', encoding="utf-8")
    similar.write_text('def value():\n    return "similar-new"\n', encoding="utf-8")
    result = _run_change_review_map(
        "--repo", str(repository), "--file", "src/api[1].py", "--format", "json"
    )

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    (file,) = report["files"]
    assert file["path"] == "src/api[1].py"
    assert (file["added"], file["deleted"]) == (1, 1)
    assert {
        (change["change"], change["line"], change["content"])
        for change in file["changes"]
    } == {
        ("added", 2, '    return "special-new"'),
        ("deleted", 2, '    return "special-old"'),
    }


def test_change_review_map_ignores_files_under_symlinked_directories(
    tmp_path: Path,
) -> None:
    repository = _init_repository(tmp_path / "project")
    source = repository / "src"
    replaced = source / "replaced"
    replaced.mkdir(parents=True)
    (source / "service.py").write_text(
        'def value():\n    return "old"\n', encoding="utf-8"
    )
    (source / "client.py").write_text(
        "from service import value\n\n\ndef actual_client():\n    return value()\n",
        encoding="utf-8",
    )
    (replaced / "client.py").write_text(
        "from service import value\n\n\ndef replaced_client():\n    return value()\n",
        encoding="utf-8",
    )
    _commit(repository, "添加服务和调用方")

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "client.py").write_text(
        "from service import value\n\n\ndef outside_client():\n    return value()\n",
        encoding="utf-8",
    )
    (replaced / "client.py").unlink()
    replaced.rmdir()
    replaced.symlink_to(outside, target_is_directory=True)
    (source / "service.py").write_text(
        'def value():\n    return "new"\n', encoding="utf-8"
    )

    result = _run_change_review_map(
        "--repo", str(repository), "--file", "src/service.py", "--format", "json"
    )

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    value_impact = next(
        impact for impact in report["impacts"] if impact["symbol"]["name"] == "value"
    )
    assert [caller["path"] for caller in value_impact["callers"]] == ["src/client.py"]


def test_change_review_map_reports_modified_functions_and_types_with_current_call_sites(
    tmp_path: Path,
) -> None:
    repository = _init_repository(tmp_path / "project")
    source = repository / "src"
    source.mkdir()
    service = source / "service.py"
    service.write_text(
        "def calculate(amount):\n    return amount\n\n"
        'class Quote:\n    currency = "USD"\n',
        encoding="utf-8",
    )
    client = source / "client.py"
    client_source = (
        "from service import Quote, calculate\n\n"
        "def build_quote():\n"
        "    amount = calculate(10)\n"
        "    return Quote(), calculate(amount)\n\n"
        "quote = Quote()\n"
    )
    client.write_text(client_source, encoding="utf-8")
    _commit(repository, "添加函数、类型和调用位置")

    service.write_text(
        "def calculate(amount):\n    return amount * 2\n\n"
        'class Quote:\n    currency = "EUR"\n',
        encoding="utf-8",
    )
    client.write_text("VERSION = 2\n\n" + client_source, encoding="utf-8")
    result = _run_change_review_map(
        "--repo", str(repository), "--file", "src/sub/../service.py", "--format", "json"
    )

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    (file,) = report["files"]
    assert file["path"] == "src/service.py"
    assert {
        (symbol["qualname"], symbol["kind"], symbol["change"], symbol["snapshot"])
        for symbol in file["symbols"]
    } == {
        ("calculate", "function", "modified", "working-tree"),
        ("Quote", "class", "modified", "working-tree"),
    }
    impacts = {impact["symbol"]["name"]: impact for impact in report["impacts"]}
    assert {
        (caller["path"], caller["line"], caller["qualname"], caller["snapshot"])
        for caller in impacts["calculate"]["callers"]
    } == {
        ("src/client.py", 6, "build_quote", "working-tree"),
        ("src/client.py", 7, "build_quote", "working-tree"),
    }
    assert {
        (caller["line"], caller["qualname"], caller["snapshot"])
        for caller in impacts["Quote"]["callers"]
    } == {
        (7, "build_quote", "working-tree"),
        (9, "<module>", "working-tree"),
    }
    assert {
        (change["change"], change["line"], change["snapshot"])
        for change in file["changes"]
    } == {
        ("deleted", 2, "base"),
        ("added", 2, "working-tree"),
        ("deleted", 5, "base"),
        ("added", 5, "working-tree"),
    }


def test_change_review_map_explains_unindexed_files_and_ignores_untracked_callers(
    tmp_path: Path,
) -> None:
    repository = _init_repository(tmp_path / "project")
    source = repository / "src"
    source.mkdir()
    service = source / "service.py"
    service.write_text("def value():\n    return 1\n", encoding="utf-8")
    skipped = repository / ".venv" / "vendor.py"
    skipped.parent.mkdir()
    skipped.write_text("def vendor():\n    return 1\n", encoding="utf-8")
    _commit(repository, "添加源码与不进入索引的文件")

    service.write_text("def value():\n    return 2\n", encoding="utf-8")
    skipped.write_text("def vendor():\n    return 2\n", encoding="utf-8")
    (source / "untracked.py").write_text(
        "from service import value\n\nvalue()\n", encoding="utf-8"
    )
    result = _run_change_review_map("--repo", str(repository), "--format", "json")

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    files = {file["path"]: file for file in report["files"]}
    assert set(files) == {".venv/vendor.py", "src/service.py"}
    assert files["src/service.py"]["supported"] is True
    unindexed = files[".venv/vendor.py"]
    assert unindexed["supported"] is False
    assert "未进入静态索引" in unindexed["reason"]
    assert unindexed["symbols"] == []
    assert all(change["symbols"] == [] for change in unindexed["changes"])
    (impact,) = report["impacts"]
    assert impact["symbol"]["name"] == "value"
    assert impact["callers"] == []

    markdown = _run_change_review_map("--repo", str(repository))
    assert markdown.returncode == 0, markdown.stderr
    for expected in (
        "## 文件差异",
        "`.venv/vendor.py`",
        "未进入静态索引",
        "## 直接影响位置",
        "### modified function `value`",
        "`src/service.py:1`（working-tree）",
        "未发现直接调用者。",
        "## 分析限制",
        "可能遗漏动态调用",
    ):
        assert expected in markdown.stdout
    assert "untracked.py" not in markdown.stdout
