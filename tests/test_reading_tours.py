from __future__ import annotations

import json
import subprocess
from pathlib import Path

from atlas.reading_tours import (
    add_range_step,
    add_symbol_step,
    create_tour,
    export_html,
    list_tours,
    load_tour,
    move_step,
    remove_step,
    update_step,
)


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


def test_reading_tour_api_tracks_symbols_ranges_and_stale_locations(
    tmp_path: Path,
) -> None:
    project = tmp_path / "api_project"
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

    tour_path = create_tour(project, "订单流程")
    function_step = add_symbol_step(
        project, tour_path, "parse_order", "从函数了解订单入口。"
    )
    class_step = add_symbol_step(
        project, tour_path, "OrderService", "查看负责订单提交的类。"
    )
    removed_step = add_range_step(
        project, tour_path, "orders.py", range_start, range_end, "待移除步骤。"
    )
    range_step = add_range_step(
        project, tour_path, "orders.py", range_start, range_end, "检查关键行范围。"
    )

    move_step(tour_path, class_step["id"], 1)
    update_step(tour_path, function_step["id"], explanation="更新后的入口讲解。")
    remove_step(tour_path, removed_step["id"])

    tour = load_tour(tour_path)
    assert [step["id"] for step in tour["steps"]] == [
        class_step["id"],
        function_step["id"],
        range_step["id"],
    ]
    assert tour["steps"][1]["explanation"] == "更新后的入口讲解。"
    assert [item["step_count"] for item in list_tours(project)] == [3]
    assert function_step["source"]["type"] == "symbol"
    assert class_step["source"]["type"] == "symbol"
    assert range_step["source"]["type"] == "range"
    assert range_step["source"]["path"] == "orders.py"
    assert range_step["source"]["start_line"] == range_start
    assert range_step["source"]["end_line"] == range_end

    output = export_html(project, tour_path, tmp_path / "orders.html")
    page = output.read_text(encoding="utf-8")
    assert "OrderService" in page and "parse_order" in page
    assert "更新后的入口讲解。" in page
    assert "检查关键行范围。" in page
    assert "TOUR_RANGE_ORIGINAL_SENTINEL" in page
    assert f"orders.py:{range_start}-{range_end}" in page
    assert '<script src="http' not in page and 'href="https://' not in page

    source_path.write_text(
        source.replace("TOUR_RANGE_ORIGINAL_SENTINEL", "TOUR_RANGE_CHANGED_SENTINEL"),
        encoding="utf-8",
    )
    stale_page = export_html(project, tour_path, tmp_path / "orders-stale.html")
    stale_html = stale_page.read_text(encoding="utf-8")
    assert "源码位置可能已变更，请维护该步骤" in stale_html
    assert "TOUR_RANGE_ORIGINAL_SENTINEL" not in stale_html
    assert "TOUR_RANGE_CHANGED_SENTINEL" not in stale_html
    assert "parse_order" in stale_html


def test_range_context_rejects_duplicate_line_insertion_and_supports_legacy_tours(
    tmp_path: Path,
) -> None:
    project = tmp_path / "context_project"
    project.mkdir()
    source_path = project / "worker.py"
    excerpt = 'checkpoint = "TOUR_CONTEXT_SENTINEL"\n'
    source = "before = True\n" + excerpt * 2 + "after = True\n"
    source_path.write_text(source, encoding="utf-8")
    tour_path = create_tour(project, "范围上下文")
    add_range_step(project, tour_path, "worker.py", 2, 2, "核对重复代码的位置。")
    tour = load_tour(tour_path)
    assert len(tour["steps"][0]["source"]["context_sha256"]) == 64

    output = tmp_path / "context.html"
    page = export_html(project, tour_path, output).read_text(encoding="utf-8")
    assert "TOUR_CONTEXT_SENTINEL" in page

    changed_source = source.replace(excerpt, excerpt * 2, 1)
    assert changed_source.splitlines()[1] == source.splitlines()[1]
    source_path.write_text(changed_source, encoding="utf-8")
    page = export_html(project, tour_path, output).read_text(encoding="utf-8")
    assert "源码周边上下文已变化" in page
    assert "需要维护此步骤" in page
    assert "TOUR_CONTEXT_SENTINEL" not in page

    del tour["steps"][0]["source"]["context_sha256"]
    tour_path.write_text(json.dumps(tour, ensure_ascii=False), encoding="utf-8")
    page = export_html(project, tour_path, output).read_text(encoding="utf-8")
    assert "TOUR_CONTEXT_SENTINEL" in page
    assert "需要维护此步骤" not in page

    source_path.write_text(
        changed_source.replace("TOUR_CONTEXT_SENTINEL", "TOUR_CONTEXT_CHANGED", 1),
        encoding="utf-8",
    )
    page = export_html(project, tour_path, output).read_text(encoding="utf-8")
    assert "源码位置可能已变更，请维护该步骤" in page
    assert "TOUR_CONTEXT_SENTINEL" not in page
    assert "TOUR_CONTEXT_CHANGED" not in page
