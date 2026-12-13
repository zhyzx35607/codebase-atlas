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
