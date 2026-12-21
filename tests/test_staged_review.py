from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from atlas.working_tree_impact import analyze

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
    _git(path, "init", "-q", "--template=")
    _git(path, "config", "user.name", "Atlas Fixture")
    _git(path, "config", "user.email", "fixture@example.invalid")
    _git(path, "config", "commit.gpgsign", "false")
    return path


def _commit(repository: Path, message: str) -> None:
    _git(repository, "add", "--all")
    _git(repository, "commit", "-qm", message)


def _run_working_tree_impact(
    repository: Path, *arguments: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "working-tree-impact",
            "--repo",
            str(repository),
            *arguments,
        ],
        cwd=_REPOSITORY,
        check=False,
        capture_output=True,
        text=True,
    )


def test_staged_empty_report_exports_without_atlas_index(tmp_path: Path) -> None:
    repository = _init_repository(tmp_path / "project")
    (repository / "README.md").write_text("已提交。\n", encoding="utf-8")
    _commit(repository, "建立空暂存审查基线")
    output = tmp_path / "reports" / "staged.md"

    result = _run_working_tree_impact(
        repository, "--scope", "staged", "--output", str(output)
    )

    assert result.returncode == 0, result.stderr
    assert "没有发现暂存文件。" in result.stdout
    assert f"已生成工作区改动影响检查清单：{output}" in result.stdout
    assert "没有发现暂存文件。" in output.read_text(encoding="utf-8")


def test_staged_scope_is_required_and_reports_a_chinese_argument_error(
    tmp_path: Path,
) -> None:
    repository = _init_repository(tmp_path / "project")

    result = _run_working_tree_impact(repository)

    assert result.returncode == 2
    assert "缺少必需参数：--scope" in result.stderr
    assert "working-tree-impact" in result.stderr


def test_staged_export_rejects_missing_index_inside_explicit_atlas_directory(
    tmp_path: Path,
) -> None:
    repository = _init_repository(tmp_path / "project")
    (repository / "README.md").write_text("已提交。\n", encoding="utf-8")
    _commit(repository, "建立空暂存审查基线")
    atlas_directory = tmp_path / "custom-atlas"
    atlas_directory.mkdir()
    output = atlas_directory / "review.md"

    result = _run_working_tree_impact(
        repository,
        "--scope",
        "staged",
        "--atlas",
        str(atlas_directory / "index.json"),
        "--output",
        str(output),
    )

    assert result.returncode == 2
    assert "检查清单必须写在仓库、Git 元数据和 Atlas 索引目录之外。" in result.stderr
    assert not output.exists()


def test_staged_references_use_index_source_locations_and_actual_statements(
    tmp_path: Path,
) -> None:
    repository = _init_repository(tmp_path / "project")
    package = repository / "shop"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "pricing.py").write_text(
        "def calculate_discount(amount):\n    return amount // 20\n",
        encoding="utf-8",
    )
    checkout = package / "checkout.py"
    checkout.write_text(
        "from shop.pricing import calculate_discount\n\n"
        "def total(amount):\n"
        "    return amount - calculate_discount(amount)\n",
        encoding="utf-8",
    )
    _commit(repository, "添加结账模块")

    (package / "pricing.py").write_text(
        "def calculate_discount(amount):\n    return amount // 10\n",
        encoding="utf-8",
    )
    checkout.write_text(
        checkout.read_text(encoding="utf-8").replace(
            "from shop.pricing import calculate_discount",
            "from shop.pricing import (\n    calculate_discount,\n)",
        ),
        encoding="utf-8",
    )
    _git(repository, "add", "shop/pricing.py", "shop/checkout.py")
    checkout.write_text("# 未暂存的内容\n", encoding="utf-8")

    report = analyze(repository, scope="staged")

    assert report["scope"] == "staged"
    assert report["analysis_scope"] == "staged_module_references"
    assert report["index_path"] is None
    changed = {entry["path"]: entry for entry in report["changed_files"]}
    assert set(changed) == {"shop/checkout.py", "shop/pricing.py"}
    pricing = changed["shop/pricing.py"]
    assert pricing["status"] == "M"
    assert pricing["analysis_complete"] is True
    assert pricing["references"] == [
        {
            "module": "shop.checkout",
            "path": "shop/checkout.py",
            "line": 1,
            "end_line": 3,
            "statement": "from shop.pricing import (\n    calculate_discount,\n)",
            "target": "shop.pricing",
            "basis": "index",
        }
    ]


def test_unborn_head_treats_staged_files_as_additions(tmp_path: Path) -> None:
    repository = _init_repository(tmp_path / "project")
    package = repository / "shop"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "pricing.py").write_text(
        "def calculate_discount(amount):\n    return amount // 20\n",
        encoding="utf-8",
    )
    (package / "checkout.py").write_text(
        "from shop.pricing import calculate_discount\n\n"
        "def total(amount):\n"
        "    return amount - calculate_discount(amount)\n",
        encoding="utf-8",
    )
    _git(repository, "add", "shop")

    report = analyze(repository, scope="staged")

    assert report["scope"] == "staged"
    assert {entry["path"]: entry["status"] for entry in report["changed_files"]} == {
        "shop/__init__.py": "A",
        "shop/checkout.py": "A",
        "shop/pricing.py": "A",
    }
    pricing = next(
        entry for entry in report["changed_files"] if entry["path"] == "shop/pricing.py"
    )
    assert pricing["analysis_complete"] is True
    assert [(entry["path"], entry["basis"]) for entry in pricing["references"]] == [
        ("shop/checkout.py", "index")
    ]
