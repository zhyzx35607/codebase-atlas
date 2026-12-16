"""复用变更审查地图，端到端核对当前改动符号的直接影响。"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from smoke_change_review_map import _git, _run_cli


def _initialize_repository(repo: Path) -> str:
    (repo / "src").mkdir(parents=True)
    (repo / "node_modules").mkdir()
    _git(repo, "init", "--quiet", "--template=")
    _git(repo, "config", "user.name", "Atlas Smoke")
    _git(repo, "config", "user.email", "atlas-smoke@example.invalid")
    _git(repo, "config", "commit.gpgsign", "false")
    fixtures = {
        "src/pricing.py": (
            "def calculate_discount(amount):\n"
            "    return amount * 0.1\n"
            "\n"
            "class DiscountPolicy:\n"
            "    rate = 0.1\n"
        ),
        "src/checkout.py": (
            "from pricing import DiscountPolicy, calculate_discount\n"
            "\n"
            "def build_invoice(amount):\n"
            "    policy = DiscountPolicy()\n"
            "    return amount - calculate_discount(amount) * policy.rate\n"
        ),
        "src/isolated.py": (
            "def isolated_discount(amount):\n    return amount * 0.1\n"
        ),
        "node_modules/unindexed.py": (
            "def unindexed_discount(amount):\n    return amount * 0.1\n"
        ),
    }
    for relative_path, contents in fixtures.items():
        (repo / relative_path).write_text(contents, encoding="utf-8")
    _git(repo, "add", "--force", "--", *fixtures)
    _git(repo, "commit", "--quiet", "-m", "建立函数、类型构造和无调用样例")
    return _git(repo, "rev-parse", "HEAD").decode("ascii").strip()


def _check_report(report: dict[str, Any], head: str) -> None:
    assert report["schema"] == "codebase-atlas.change-review-map.v1", report
    assert (report["base"], report["base_revision"], report["head"]) == (
        "HEAD",
        head,
        "working-tree",
    ), report
    files = {entry["path"]: entry for entry in report["files"]}
    assert set(files) == {
        "src/pricing.py",
        "src/isolated.py",
        "node_modules/unindexed.py",
    }, files
    pricing = files["src/pricing.py"]
    assert pricing["supported"] is True, pricing
    assert (pricing["added"], pricing["deleted"]) == (2, 2), pricing
    assert {
        (symbol["name"], symbol["kind"], symbol["line"])
        for symbol in pricing["symbols"]
    } == {
        ("calculate_discount", "function", 1),
        ("DiscountPolicy", "class", 4),
    }, pricing
    assert {
        (change["line"], change["content"])
        for change in pricing["changes"]
        if change["change"] == "added"
    } == {(2, "    return amount * 0.2"), (5, "    rate = 0.2")}, pricing

    impacts = {entry["symbol"]["name"]: entry for entry in report["impacts"]}
    assert set(impacts) == {
        "calculate_discount",
        "DiscountPolicy",
        "isolated_discount",
    }, impacts
    for name, definition_line, caller_line, source in (
        ("calculate_discount", 1, 5, "calculate_discount(amount)"),
        ("DiscountPolicy", 4, 4, "DiscountPolicy()"),
    ):
        impact = impacts[name]
        symbol = impact["symbol"]
        assert (
            symbol["path"],
            symbol["line"],
            symbol["change"],
            symbol["snapshot"],
        ) == ("src/pricing.py", definition_line, "modified", "working-tree"), symbol
        (caller,) = impact["callers"]
        assert (
            caller["path"],
            caller["line"],
            caller["qualname"],
            caller["snapshot"],
        ) == ("src/checkout.py", caller_line, "build_invoice", "working-tree"), caller
        assert source in caller["source"], caller
    assert impacts["isolated_discount"]["callers"] == [], impacts

    unindexed = files["node_modules/unindexed.py"]
    assert unindexed["supported"] is False, unindexed
    assert "未进入静态索引" in unindexed["reason"], unindexed
    assert unindexed["symbols"] == [], unindexed


def main() -> None:
    temporary_root = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-changed-symbol-impact-", dir=temporary_root
    ) as temporary:
        root = Path(temporary).resolve()
        repo = root / "shop"
        head = _initialize_repository(repo)
        for relative_path in (
            "src/pricing.py",
            "src/isolated.py",
            "node_modules/unindexed.py",
        ):
            source = repo / relative_path
            source.write_text(
                source.read_text(encoding="utf-8").replace("0.1", "0.2"),
                encoding="utf-8",
            )
        _git(repo, "add", "--", "src/isolated.py")

        _check_report(json.loads(_run_cli(repo, "--format", "json")), head)
        uncalled = _run_cli(repo, "--file", "src/isolated.py")
        assert "isolated_discount" in uncalled, uncalled
        assert "未发现直接调用者。" in uncalled, uncalled
        unindexed = _run_cli(repo, "--file", "node_modules/unindexed.py")
        assert "未进入静态索引" in unindexed, unindexed
        assert "无法进行符号分析" in unindexed, unindexed

        output = root / "reports" / "changed-symbol-impact.md"
        _run_cli(repo, "--file", "src/pricing.py", "--output", str(output))
        markdown = output.read_text(encoding="utf-8")
        for expected in (
            "# 变更审查地图",
            "calculate_discount",
            "DiscountPolicy",
            "src/pricing.py:1",
            "src/pricing.py:4",
            "src/checkout.py:4",
            "src/checkout.py:5",
            "build_invoice",
            "DiscountPolicy()",
            "calculate_discount(amount)",
        ):
            assert expected in markdown, f"Markdown 缺少 {expected!r}：\n{markdown}"
        for excluded in ("src/isolated.py", "node_modules/unindexed.py"):
            assert excluded not in markdown, f"Markdown 包含范围外文件 {excluded!r}"

    print(
        "改动符号影响冒烟通过：函数、类型构造、调用源码行号、文件筛选、"
        "Markdown 导出、无调用与未索引提示及只读性均已核对。"
    )


if __name__ == "__main__":
    main()
