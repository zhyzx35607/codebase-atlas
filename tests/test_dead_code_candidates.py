from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest

from atlas.dead_code_candidates import analyze
from codebase_atlas.cli import main

PROJECT = (
    Path(__file__).resolve().parents[1]
    / "examples"
    / "dead_code_candidates"
    / "project"
)


def test_cli_exports_unreferenced_and_public_entrypoint_candidates(
    tmp_path: Path, capsys
) -> None:
    html_path = tmp_path / "review.html"
    csv_path = tmp_path / "review.csv"

    status = main(
        [
            "dead-code-candidates",
            str(PROJECT),
            "--html",
            str(html_path),
            "--csv",
            str(csv_path),
        ]
    )

    captured = capsys.readouterr()
    assert status == 0
    assert "legacy_cache_key" in captured.out
    assert "plugin_hook（__all__ 公开导出）" in captured.out

    report = analyze(PROJECT)
    candidates = {item["symbol"]: item for item in report["candidates"]}
    orphan = candidates["legacy_cache_key"]
    public = candidates["plugin_hook"]
    public_method = next(
        item
        for item in report["candidates"]
        if item["qualname"] == "PluginExtension.handle_event"
    )
    orphan_source_line = next(
        number
        for number, line in enumerate(
            (PROJECT / "sample_service" / "orphan.py")
            .read_text(encoding="utf-8")
            .splitlines(),
            1,
        )
        if line.startswith("def legacy_cache_key(")
    )
    assert orphan["status"] == "未发现调用者"
    assert orphan["path"] == "sample_service/orphan.py"
    assert orphan["line"] == orphan_source_line
    assert orphan["review_flags"] == []
    assert public["status"] == "未发现调用者"
    assert "__all__ 公开导出" in public["review_flags"]
    assert "__all__ 公开导出" in public_method["review_flags"]

    html_document = html_path.read_text(encoding="utf-8")
    orphan_uri = (PROJECT / orphan["path"]).resolve().as_uri() + f"#L{orphan['line']}"
    assert f"{orphan['path']}:{orphan['line']}" in html_document
    assert orphan_uri in html_document
    assert "未发现可解析的项目内直接调用者不代表函数可以删除" in html_document
    assert "plugin_hook" in html_document
    assert "__all__ 公开导出" in html_document

    rows = list(csv.DictReader(io.StringIO(csv_path.read_text(encoding="utf-8-sig"))))
    csv_by_symbol = {row["symbol"]: row for row in rows}
    assert csv_by_symbol["legacy_cache_key"]["path"] == orphan["path"]
    assert int(csv_by_symbol["legacy_cache_key"]["line"]) == orphan["line"]
    assert csv_by_symbol["legacy_cache_key"]["status"] == "未发现调用者"
    assert "__all__ 公开导出" in csv_by_symbol["plugin_hook"]["review_flags"]
    method_row = csv_by_symbol["handle_event"]
    assert method_row["path"] == public_method["path"]
    assert int(method_row["line"]) == public_method["line"]
    assert "__all__ 公开导出" in method_row["review_flags"]


def test_cli_refuses_to_overwrite_python_source(tmp_path: Path) -> None:
    source_path = PROJECT / "sample_service" / "orphan.py"
    original_source = source_path.read_text(encoding="utf-8")

    with pytest.raises(SystemExit) as result:
        main(
            [
                "dead-code-candidates",
                str(PROJECT),
                "--html",
                str(tmp_path / "review.html"),
                "--csv",
                str(source_path),
            ]
        )

    assert result.value.code == 2
    assert source_path.read_text(encoding="utf-8") == original_source
