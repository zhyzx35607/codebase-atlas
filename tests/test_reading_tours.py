from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from atlas.reading_tours import add_range_step, create_tour, export_html


def test_offline_reading_route_embeds_file_commit_history_and_diffs(
    tmp_path: Path,
) -> None:
    project = tmp_path / "history_project"
    project.mkdir()
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    subprocess.run(
        ["git", "-C", str(project), "config", "user.name", "路线测试作者"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(project), "config", "user.email", "fixture"],
        check=True,
    )
    source = project / "worker.py"
    source.write_text('def run():\n    return "v1"\n', encoding="utf-8")
    subprocess.run(["git", "-C", str(project), "add", "worker.py"], check=True)
    subprocess.run(
        ["git", "-C", str(project), "commit", "-qm", "新增任务入口"], check=True
    )
    source.write_text('def run():\n    return "v2"\n', encoding="utf-8")
    subprocess.run(["git", "-C", str(project), "add", "worker.py"], check=True)
    subprocess.run(
        ["git", "-C", str(project), "commit", "-qm", "调整任务输出"], check=True
    )

    tour_path = create_tour(project, "任务流程")
    add_range_step(project, tour_path, "worker.py", 1, 2, "从入口追溯任务输出的变化。")
    output = export_html(project, tour_path, tmp_path / "route.html")
    page = output.read_text(encoding="utf-8")

    assert "Git 修改历史" in page
    assert "路线测试作者" in page
    assert "新增任务入口" in page and "调整任务输出" in page
    assert "return &quot;v1&quot;" in page and "return &quot;v2&quot;" in page


def test_tour_cli_creates_maintains_and_exports_offline_reading_route(
    tmp_path: Path,
) -> None:
    project = tmp_path / "sample_project"
    project.mkdir()
    source = """\
def parse_order(raw):
    return {"id": raw, "accepted": True}

class OrderService:
    def submit(self, raw):
        return parse_order(raw)

def format_receipt(order):
    return f"Order {order['id']}"

def tour_checkpoint():
    return "TOUR_RANGE_ORIGINAL_SENTINEL"
"""
    source_path = project / "orders.py"
    source_path.write_text(source, encoding="utf-8")
    source_lines = source.splitlines()
    range_start = next(
        number
        for number, line in enumerate(source_lines, start=1)
        if line == "def tour_checkpoint():"
    )
    range_end = range_start + 1

    environment = os.environ.copy()
    source_root = str(Path(__file__).resolve().parents[1] / "src")
    environment["PYTHONPATH"] = os.pathsep.join(
        part for part in (source_root, environment.get("PYTHONPATH", "")) if part
    )

    def atlas(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "codebase_atlas", *args],
            check=True,
            capture_output=True,
            text=True,
            env=environment,
        )

    atlas("scan", str(project), "--out", str(project / ".atlas"))
    atlas("tour", "create", str(project), "getting-started")
    atlas(
        "tour",
        "add",
        str(project),
        "getting-started",
        "--symbol",
        "parse_order",
        "--explanation",
        "从这个函数看懂订单入口。",
    )
    atlas(
        "tour",
        "add",
        str(project),
        "getting-started",
        "--symbol",
        "OrderService",
        "--explanation",
        "接着看负责提交订单的核心类。",
    )
    atlas(
        "tour",
        "add",
        str(project),
        "getting-started",
        "--file",
        "orders.py",
        "--start",
        str(range_start),
        "--end",
        str(range_end),
        "--explanation",
        "最后查看源码中的行范围。",
    )
    atlas(
        "tour",
        "add",
        str(project),
        "getting-started",
        "--file",
        "orders.py",
        "--start",
        str(range_start),
        "--end",
        str(range_end),
        "--explanation",
        "这个临时步骤将被移除。",
    )

    atlas("tour", "move", str(project), "getting-started", "2", "--to", "1")
    atlas(
        "tour",
        "edit",
        str(project),
        "getting-started",
        "2",
        "--explanation",
        "更新后的订单入口讲解。",
    )
    atlas("tour", "remove", str(project), "getting-started", "4")
    listed = atlas("tour", "list", str(project), "getting-started")

    tour_path = project / "reading_tours" / "getting-started.json"
    saved_tour = tour_path.read_text(encoding="utf-8")
    assert saved_tour.index("OrderService") < saved_tour.index("parse_order")
    assert "更新后的订单入口讲解。" in saved_tour
    assert "临时步骤将被移除" not in saved_tour
    assert "OrderService" in listed.stdout and "parse_order" in listed.stdout

    exported = tmp_path / "getting-started.html"
    atlas(
        "tour",
        "export",
        str(project),
        "getting-started",
        "--out",
        str(exported),
    )
    html = exported.read_text(encoding="utf-8")
    assert "OrderService" in html and "parse_order" in html
    assert "更新后的订单入口讲解。" in html
    assert "最后查看源码中的行范围。" in html
    assert f"orders.py:{range_start}" in html
    assert "TOUR_RANGE_ORIGINAL_SENTINEL" in html
    assert '<script src="http' not in html and 'href="https://' not in html

    changed_source = source.replace(
        "TOUR_RANGE_ORIGINAL_SENTINEL", "TOUR_RANGE_CHANGED_SENTINEL"
    )
    source_path.write_text(changed_source, encoding="utf-8")
    atlas(
        "tour",
        "export",
        str(project),
        "getting-started",
        "--out",
        str(exported),
    )
    stale_html = exported.read_text(encoding="utf-8")
    assert "源码位置可能已变更，请维护该步骤" in stale_html
    assert "TOUR_RANGE_ORIGINAL_SENTINEL" not in stale_html
    assert "TOUR_RANGE_CHANGED_SENTINEL" not in stale_html
    assert "parse_order" in stale_html
