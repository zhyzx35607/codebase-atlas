import contextlib
import html
import io
from pathlib import Path

from atlas.duplicate_blocks import find_duplicates
from codebase_atlas.cli import main


def test_duplicates_cli_reports_locations_and_honors_excluded_directory(tmp_path):
    project = Path(__file__).parents[1] / "examples" / "duplicate_blocks"
    report = tmp_path / "duplicates.html"
    output = io.StringIO()

    with contextlib.redirect_stdout(output):
        assert (
            main(
                [
                    "duplicates",
                    str(project),
                    "--min-tokens",
                    "30",
                    "--exclude",
                    "excluded",
                    "--html",
                    str(report),
                ]
            )
            == 0
        )

    terminal = output.getvalue()
    rendered = report.read_text(encoding="utf-8")
    groups = find_duplicates(project, min_tokens=30, exclude_dirs=["excluded"])

    assert "完全重复" in terminal
    assert "仅忽略空白后重复" in rendered
    assert "完全重复" in rendered
    assert "excluded/copied.py" not in terminal + rendered
    assert "approximate.py" not in terminal + rendered

    locations = {
        occurrence.path.as_posix(): occurrence
        for group in groups
        for occurrence in group.occurrences
    }
    assert {
        "orders/first.py",
        "orders/second.py",
        "layout/shallow.py",
        "layout/deep.py",
    } <= locations.keys()
    for relative_path, occurrence in locations.items():
        source_lines = (
            (project / relative_path).read_text(encoding="utf-8").splitlines()
        )
        expected = "\n".join(
            source_lines[occurrence.start_line - 1 : occurrence.end_line]
        ).strip()
        assert occurrence.source.strip() in expected
        assert (
            f"{relative_path}：第 {occurrence.start_line}–{occurrence.end_line} 行"
            in rendered
        )
        assert html.escape(occurrence.source) in rendered
