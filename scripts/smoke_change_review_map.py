"""用真实 Git 工作区和 Atlas CLI 冒烟验证变更审查地图。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPOSITORY = Path(__file__).resolve().parents[1]


def _git(repo: Path, *arguments: str) -> bytes:
    return subprocess.check_output(
        ["git", "--no-optional-locks", "-C", str(repo), *arguments], timeout=60
    )


def _repository_state(repo: Path) -> tuple[bytes, dict[str, bytes]]:
    status = _git(repo, "status", "--porcelain", "-z", "--untracked-files=all")
    sources = {
        path.relative_to(repo).as_posix(): path.read_bytes()
        for path in repo.rglob("*")
        if not path.relative_to(repo).is_relative_to(".git") and path.is_file()
    }
    return status, sources


def _run_cli(repo: Path, *arguments: str) -> str:
    status, sources = _repository_state(repo)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "change-review-map",
            "--repo",
            str(repo),
            *arguments,
        ],
        cwd=REPOSITORY,
        check=False,
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )
    after_status, after_sources = _repository_state(repo)
    assert after_status == status, f"Git 状态发生变化：{status!r} → {after_status!r}"
    assert after_sources == sources, "Atlas 修改了工作区文件或源码字节"
    assert result.returncode == 0, (
        f"change-review-map 执行失败（{result.returncode}）：\n"
        f"{result.stdout}\n{result.stderr}"
    )
    return result.stdout


def _initialize_repository(repo: Path) -> tuple[str, str]:
    source = repo / "src"
    source.mkdir(parents=True)
    _git(repo, "init", "--quiet", "--template=")
    _git(repo, "config", "user.name", "Atlas Smoke")
    _git(repo, "config", "user.email", "atlas-smoke@example.invalid")
    _git(repo, "config", "commit.gpgsign", "false")
    (source / "pricing.py").write_text(
        "def calculate_discount(amount):\n    return amount * 0.1\n", encoding="utf-8"
    )
    (source / "checkout.py").write_text(
        "from pricing import calculate_discount\n\n"
        "def build_invoice(amount):\n"
        "    return amount - calculate_discount(amount)\n",
        encoding="utf-8",
    )
    (source / "legacy.py").write_text(
        "def legacy_rate():\n    return 0.05\n", encoding="utf-8"
    )
    (repo / "notes.txt").write_text("旧价目说明\n", encoding="utf-8")
    _git(repo, "add", "--", "src", "notes.txt")
    _git(repo, "commit", "--quiet", "-m", "建立折扣与结账流程")
    base = _git(repo, "rev-parse", "HEAD").decode("ascii").strip()

    (source / "shipping.py").write_text(
        "def shipping_fee(amount):\n    return 5 if amount < 50 else 0\n",
        encoding="utf-8",
    )
    _git(repo, "add", "--", "src/shipping.py")
    _git(repo, "commit", "--quiet", "-m", "增加运费规则")
    return base, _git(repo, "rev-parse", "HEAD").decode("ascii").strip()


def _modify_working_tree(repo: Path) -> None:
    source = repo / "src"
    (source / "pricing.py").write_text(
        "def calculate_discount(amount):\n    return amount * 0.2\n", encoding="utf-8"
    )
    (source / "campaign.py").write_text(
        "def campaign_rate():\n    return 0.25\n", encoding="utf-8"
    )
    _git(repo, "add", "--", "src/campaign.py")
    (source / "legacy.py").unlink()
    (repo / "notes.txt").write_text("更新价目说明\n", encoding="utf-8")
    status = _git(repo, "status", "--porcelain", "-z", "--untracked-files=all")
    assert set(status.split(b"\0")) == {
        b" M notes.txt",
        b"A  src/campaign.py",
        b" D src/legacy.py",
        b" M src/pricing.py",
        b"",
    }, f"临时 Git 仓库的状态与冒烟场景不符：{status!r}"


def _check_working_tree_report(report: dict[str, Any], head: str) -> None:
    assert report["schema"] == "codebase-atlas.change-review-map.v1"
    assert (report["base"], report["base_revision"]) == ("HEAD", head), report
    assert report["head"] == "working-tree", report
    files = {file["path"]: file for file in report["files"]}
    assert {path: file["status"] for path, file in files.items()} == {
        "notes.txt": "M",
        "src/campaign.py": "A",
        "src/legacy.py": "D",
        "src/pricing.py": "M",
    }, report["files"]
    notes = files["notes.txt"]
    assert notes["supported"] is False and notes["reason"], notes
    assert notes["symbols"] == [], notes

    pricing = files["src/pricing.py"]
    assert (pricing["added"], pricing["deleted"]) == (1, 1), pricing
    assert {
        (change["change"], change["line"], change["content"])
        for change in pricing["changes"]
    } == {
        ("added", 2, "    return amount * 0.2"),
        ("deleted", 2, "    return amount * 0.1"),
    }, pricing

    impacts = {impact["symbol"]["name"]: impact for impact in report["impacts"]}
    for name, path, change, snapshot in (
        ("campaign_rate", "src/campaign.py", "added", "working-tree"),
        ("legacy_rate", "src/legacy.py", "deleted", "base"),
        ("calculate_discount", "src/pricing.py", "modified", "working-tree"),
    ):
        symbol = impacts[name]["symbol"]
        assert (
            symbol["path"],
            symbol["line"],
            symbol["change"],
            symbol["snapshot"],
        ) == (
            path,
            1,
            change,
            snapshot,
        ), symbol
    (caller,) = impacts["calculate_discount"]["callers"]
    assert (caller["path"], caller["line"], caller["qualname"]) == (
        "src/checkout.py",
        4,
        "build_invoice",
    ), caller
    assert "calculate_discount(amount)" in caller["source"], caller


def main() -> None:
    with tempfile.TemporaryDirectory(
        prefix="atlas-change-review-map-", dir=os.environ.get("TMPDIR") or None
    ) as temporary:
        root = Path(temporary).resolve()
        repo = root / "shop"
        base, head = _initialize_repository(repo)
        empty = _run_cli(repo)
        assert "没有发现已跟踪文件的变更" in empty, empty

        _modify_working_tree(repo)
        _check_working_tree_report(json.loads(_run_cli(repo, "--format", "json")), head)

        output = root / "reports" / "change-review-map.md"
        _run_cli(
            repo,
            "--base",
            base,
            "--file",
            "src/pricing.py",
            "--file",
            "src/shipping.py",
            "--output",
            str(output),
        )
        markdown = output.read_text(encoding="utf-8")
        for expected in (
            "# 变更审查地图",
            "src/pricing.py:1",
            "src/checkout.py:4",
            "src/shipping.py:1",
            "shipping_fee",
        ):
            assert expected in markdown, f"Markdown 缺少 {expected!r}：\n{markdown}"
        for excluded in ("notes.txt", "src/campaign.py", "src/legacy.py"):
            assert excluded not in markdown, f"Markdown 包含范围外的文件 {excluded!r}"

    print(
        "变更审查地图冒烟通过：真实 Git 差异、源码位置、Markdown 导出与只读性均已核对。"
    )


if __name__ == "__main__":
    main()
