from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _atlas(*arguments: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    source_root = str(REPOSITORY / "src")
    environment["PYTHONPATH"] = os.pathsep.join(
        part for part in (source_root, environment.get("PYTHONPATH", "")) if part
    )
    return subprocess.run(
        [sys.executable, "-m", "codebase_atlas", *arguments],
        cwd=REPOSITORY,
        env=environment,
        check=check,
        capture_output=True,
        text=True,
    )


def test_tour_add_cli_disambiguates_symbols_with_path_filter(tmp_path: Path) -> None:
    project = tmp_path / "sample_project"
    project.mkdir()
    (project / "alpha.py").write_text(
        "def parse_record(value):\n    return value\n", encoding="utf-8"
    )
    (project / "beta.py").write_text(
        'def parse_record(value):\n    return {"value": value}\n',
        encoding="utf-8",
    )

    _atlas("scan", str(project), "--out", str(project / ".atlas"))
    _atlas("tour", "create", str(project), "reading-records")
    ambiguous = _atlas(
        "tour",
        "add",
        str(project),
        "reading-records",
        "--symbol",
        "parse_record",
        "--explanation",
        "查看记录解析入口。",
        check=False,
    )

    assert ambiguous.returncode != 0
    assert "--path-filter" in ambiguous.stderr

    _atlas(
        "tour",
        "add",
        str(project),
        "reading-records",
        "--symbol",
        "parse_record",
        "--path-filter",
        "beta.py",
        "--explanation",
        "查看 beta 模块的解析入口。",
    )

    tour = json.loads(
        (project / "reading_tours" / "reading-records.json").read_text(encoding="utf-8")
    )
    assert len(tour["steps"]) == 1
    assert tour["steps"][0]["source"]["path"] == "beta.py"


def test_tour_cli_creates_maintains_and_exports_offline_reading_route(
    tmp_path: Path,
) -> None:
    project = tmp_path / "orders_project"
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
    range_start = source.splitlines().index("def tour_checkpoint():") + 1
    range_end = range_start + 1

    _atlas("scan", str(project), "--out", str(project / ".atlas"))
    _atlas("tour", "create", str(project), "getting-started")
    _atlas(
        "tour",
        "add",
        str(project),
        "getting-started",
        "--symbol",
        "parse_order",
        "--explanation",
        "从这个函数看懂订单入口。",
    )
    _atlas(
        "tour",
        "add",
        str(project),
        "getting-started",
        "--symbol",
        "OrderService",
        "--explanation",
        "接着看负责提交订单的核心类。",
    )
    for explanation in ("最后查看源码中的行范围。", "这个临时步骤将被移除。"):
        _atlas(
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
            explanation,
        )

    _atlas("tour", "move", str(project), "getting-started", "2", "--to", "1")
    _atlas(
        "tour",
        "edit",
        str(project),
        "getting-started",
        "2",
        "--explanation",
        "更新后的订单入口讲解。",
    )
    _atlas("tour", "remove", str(project), "getting-started", "4")
    listed = _atlas("tour", "list", str(project), "getting-started")

    tour_path = project / "reading_tours" / "getting-started.json"
    tour = json.loads(tour_path.read_text(encoding="utf-8"))
    steps = tour["steps"]
    range_source = steps[2]["source"]
    assert len(steps) == 3
    assert [step["title"] for step in steps[:2]] == ["OrderService", "parse_order"]
    assert steps[1]["explanation"] == "更新后的订单入口讲解。"
    assert steps[2]["explanation"] == "最后查看源码中的行范围。"
    assert range_source["type"] == "range"
    assert range_source["path"] == "orders.py"
    assert range_source["start_line"] == range_start
    assert range_source["end_line"] == range_end
    assert len(range_source["sha256"]) == 64
    assert "临时步骤将被移除" not in tour_path.read_text(encoding="utf-8")
    assert "OrderService" in listed.stdout and "parse_order" in listed.stdout

    exported = tmp_path / "getting-started.html"
    _atlas(
        "tour",
        "export",
        str(project),
        "getting-started",
        "--out",
        str(exported),
    )
    html = exported.read_text(encoding="utf-8")
    assert "OrderService" in html and "parse_order" in html
    assert "TOUR_RANGE_ORIGINAL_SENTINEL" in html
    assert "更新后的订单入口讲解。" in html
    assert "最后查看源码中的行范围。" in html
    assert f"orders.py:{range_start}-{range_end}" in html
    assert '<script src="http' not in html and 'href="https://' not in html
    main_html = html.split("<main>", 1)[1].split("</main>", 1)[0]
    assert main_html.index("<h2>OrderService</h2>") < main_html.index(
        "<h2>parse_order</h2>"
    )
    assert "这个临时步骤将被移除。" not in main_html
    assert "<link " not in html.lower() and "@import" not in html.lower()

    source_path.write_text(
        source.replace("TOUR_RANGE_ORIGINAL_SENTINEL", "TOUR_RANGE_CHANGED_SENTINEL"),
        encoding="utf-8",
    )
    _atlas(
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
    stale_main_html = stale_html.split("<main>", 1)[1].split("</main>", 1)[0]
    assert stale_main_html.index("<h2>OrderService</h2>") < stale_main_html.index(
        "<h2>parse_order</h2>"
    )
    assert "这个临时步骤将被移除。" not in stale_main_html


def test_tour_export_hides_symbol_after_its_indexed_range_changes(
    tmp_path: Path,
) -> None:
    project = tmp_path / "symbol_project"
    project.mkdir()
    source_path = project / "worker.py"
    source_path.write_text(
        'def process_order():\n    return "TOUR_SYMBOL_ORIGINAL_SENTINEL"\n',
        encoding="utf-8",
    )

    _atlas("scan", str(project), "--out", str(project / ".atlas"))
    _atlas("tour", "create", str(project), "worker-tour")
    _atlas(
        "tour",
        "add",
        str(project),
        "worker-tour",
        "--symbol",
        "process_order",
        "--explanation",
        "从订单处理函数开始阅读。",
    )

    source_path.write_text(
        "def process_order():\n"
        '    status = "TOUR_SYMBOL_CHANGED_SENTINEL"\n'
        "    return status\n",
        encoding="utf-8",
    )
    _atlas("scan", str(project), "--out", str(project / ".atlas"))

    exported = tmp_path / "worker-tour.html"
    _atlas(
        "tour",
        "export",
        str(project),
        "worker-tour",
        "--out",
        str(exported),
    )
    html = exported.read_text(encoding="utf-8")

    assert "符号位置已变化" in html
    assert "需要维护此步骤" in html
    assert "TOUR_SYMBOL_ORIGINAL_SENTINEL" not in html
    assert "TOUR_SYMBOL_CHANGED_SENTINEL" not in html
