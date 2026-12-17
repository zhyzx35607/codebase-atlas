from __future__ import annotations

import json
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest

from codebase_atlas.cli import main


class _SearchPage(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.identifiers: list[str] = []
        self.hrefs: list[str] = []
        self.assets: list[str] = []

    def handle_starttag(
        self, tag: str, attributes: list[tuple[str, str | None]]
    ) -> None:
        values = dict(attributes)
        if values.get("id"):
            self.identifiers.append(str(values["id"]))
        if values.get("href"):
            self.hrefs.append(str(values["href"]))
        if values.get("src"):
            self.assets.append(str(values["src"]))
        if tag == "link" and values.get("href"):
            self.assets.append(str(values["href"]))


@pytest.fixture
def mixed_search_atlas(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    project = tmp_path / "project"
    sources = {
        "python/catalog.py": (
            "raise RuntimeError('scanned source must not execute')\n"
            "\n"
            "def build_catalog():\n"
            "    before = 'BEFORE_CONTEXT'\n"
            "    marker = 'literal-only-83a70 商品 <&>'\n"
            "    after = 'AFTER_CONTEXT'\n"
            "    return marker\n"
        ),
        "archive/catalog.py": "def build_catalog():\n    return 'archive'\n",
        "rust/src/lib.rs": (
            "pub fn build_catalog() -> &'static str {\n"
            '    let before = "BEFORE_CONTEXT";\n'
            '    let marker = "literal-only-83a70 商品 <&>";\n'
            '    let after = "AFTER_CONTEXT";\n'
            "    marker\n"
            "}\n"
        ),
    }
    for relative_path, source in sources.items():
        path = project / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    atlas = tmp_path / "atlas"
    assert main(["scan", str(project), "--out", str(atlas)]) == 0
    capsys.readouterr()
    return atlas


def _search_report(
    atlas: Path,
    capsys: pytest.CaptureFixture[str],
    query: str,
    *options: str,
) -> dict[str, Any]:
    assert (
        main(["search", query, "--atlas", str(atlas), "--format", "json", *options])
        == 0
    )
    output = capsys.readouterr()
    assert output.err == ""
    return json.loads(output.out)


def test_default_search_json_retains_the_legacy_contract(
    mixed_search_atlas: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = _search_report(mixed_search_atlas, capsys, "build_catalog")

    assert set(report) == {"schema", "data"}
    assert report["schema"] == "codebase-atlas.symbol-search.v1"
    assert set(report["data"]) == {"query", "kind", "results"}
    assert report["data"]["query"] == "build_catalog"
    assert report["data"]["kind"] is None
    assert len(report["data"]["results"]) == 3
    for result in report["data"]["results"]:
        assert set(result) == {
            "id",
            "name",
            "qualname",
            "kind",
            "type",
            "path",
            "line",
            "source",
            "score",
        }


def test_explicit_symbol_mode_matches_the_default_results(
    mixed_search_atlas: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    default = _search_report(mixed_search_atlas, capsys, "build_catalog")
    explicit = _search_report(
        mixed_search_atlas, capsys, "build_catalog", "--mode", "symbol"
    )

    assert explicit["data"]["results"] == default["data"]["results"]


@pytest.mark.parametrize("mode", ["symbol", "text"])
@pytest.mark.parametrize(
    ("path_filter", "expected_paths"),
    [
        ("python", {"python/catalog.py"}),
        ("archive/catalog.py", {"archive/catalog.py"}),
        ("rust/**/*.rs", {"rust/src/lib.rs"}),
        ("**/catalog.py", {"archive/catalog.py", "python/catalog.py"}),
        ("not-present", set()),
    ],
)
def test_search_filters_paths_by_substring_or_glob(
    mixed_search_atlas: Path,
    capsys: pytest.CaptureFixture[str],
    mode: str,
    path_filter: str,
    expected_paths: set[str],
) -> None:
    report = _search_report(
        mixed_search_atlas,
        capsys,
        "build_catalog",
        "--mode",
        mode,
        "--path",
        path_filter,
    )

    assert {result["path"] for result in report["data"]["results"]} == expected_paths


@pytest.mark.parametrize("mode", ["symbol", "text"])
@pytest.mark.parametrize(
    ("language", "expected_paths"),
    [
        ("python", {"archive/catalog.py", "python/catalog.py"}),
        ("py", {"archive/catalog.py", "python/catalog.py"}),
        ("rust", {"rust/src/lib.rs"}),
        ("rs", {"rust/src/lib.rs"}),
    ],
)
def test_search_filters_languages_and_accepts_aliases(
    mixed_search_atlas: Path,
    capsys: pytest.CaptureFixture[str],
    mode: str,
    language: str,
    expected_paths: set[str],
) -> None:
    report = _search_report(
        mixed_search_atlas,
        capsys,
        "build_catalog",
        "--mode",
        mode,
        "--language",
        language,
    )

    assert {result["path"] for result in report["data"]["results"]} == expected_paths


def test_text_mode_finds_body_literals_at_their_original_lines(
    mixed_search_atlas: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    symbol_report = _search_report(mixed_search_atlas, capsys, "literal-only-83a70")
    text_report = _search_report(
        mixed_search_atlas, capsys, "literal-only-83a70", "--mode", "text"
    )

    assert symbol_report["data"]["results"] == []
    assert {
        (result["path"], result["line"]) for result in text_report["data"]["results"]
    } == {("python/catalog.py", 5), ("rust/src/lib.rs", 3)}


@pytest.mark.parametrize(
    ("language", "path", "line"),
    [("python", "python/catalog.py", 5), ("rust", "rust/src/lib.rs", 3)],
)
@pytest.mark.parametrize("context", [0, 1])
def test_text_context_preserves_excerpt_start_and_match_line(
    mixed_search_atlas: Path,
    capsys: pytest.CaptureFixture[str],
    language: str,
    path: str,
    line: int,
    context: int,
) -> None:
    report = _search_report(
        mixed_search_atlas,
        capsys,
        "literal-only-83a70",
        "--mode",
        "text",
        "--language",
        language,
        "--context",
        str(context),
    )

    results = report["data"]["results"]
    assert len(results) == 1
    result = results[0]
    assert result["path"] == path
    assert result["line"] == line
    assert result["source_line"] == line - context
    source_lines = result["source"].splitlines()
    assert len(source_lines) == 2 * context + 1
    assert "literal-only-83a70" in source_lines[context]
    if context:
        assert "BEFORE_CONTEXT" in source_lines[0]
        assert "AFTER_CONTEXT" in source_lines[-1]


def test_text_context_is_numbered_from_the_excerpt_start(
    mixed_search_atlas: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(
            [
                "search",
                "literal-only-83a70",
                "--atlas",
                str(mixed_search_atlas),
                "--mode",
                "text",
                "--path",
                "python/catalog.py",
                "--context",
                "1",
            ]
        )
        == 0
    )
    output = capsys.readouterr().out

    assert "python/catalog.py:5" in output
    assert "4 |     before = 'BEFORE_CONTEXT'" in output
    assert "5 |     marker = 'literal-only-83a70 商品 <&>'" in output
    assert "6 |     after = 'AFTER_CONTEXT'" in output


def test_text_filters_are_applied_before_the_result_limit(
    mixed_search_atlas: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = _search_report(
        mixed_search_atlas,
        capsys,
        "BEFORE_CONTEXT",
        "--mode",
        "text",
        "--path",
        "rust/src/*.rs",
        "--language",
        "rs",
        "--limit",
        "1",
    )

    assert [result["path"] for result in report["data"]["results"]] == [
        "rust/src/lib.rs"
    ]


def test_text_search_uses_the_indexed_source_snapshot(
    mixed_search_atlas: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = mixed_search_atlas.parent / "project" / "python" / "catalog.py"
    source.write_text("raise RuntimeError('changed since scan')\n", encoding="utf-8")
    report = _search_report(
        mixed_search_atlas,
        capsys,
        "literal-only-83a70",
        "--mode",
        "text",
        "--path",
        "python/catalog.py",
    )

    assert len(report["data"]["results"]) == 1
    assert report["data"]["results"][0]["line"] == 5
    assert "literal-only-83a70" in report["data"]["results"][0]["source"]


@pytest.mark.parametrize(
    "options",
    [
        ["--context", "-1"],
        ["--context", "1.5"],
        ["--mode", "unknown"],
        ["--language", "javascript"],
    ],
)
def test_search_rejects_invalid_new_options(
    capsys: pytest.CaptureFixture[str], options: list[str]
) -> None:
    with pytest.raises(SystemExit) as failure:
        main(["search", "build_catalog", *options])

    assert failure.value.code == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert options[0] in output.err


@pytest.mark.parametrize("index_file", [False, True])
@pytest.mark.parametrize(
    ("mode", "query", "match_line"),
    [("symbol", "build_catalog", 3), ("text", "literal-only-83a70", 5)],
)
def test_search_html_stdout_is_offline_and_has_working_line_anchors(
    mixed_search_atlas: Path,
    capsys: pytest.CaptureFixture[str],
    index_file: bool,
    mode: str,
    query: str,
    match_line: int,
) -> None:
    index = mixed_search_atlas / "index.json" if index_file else mixed_search_atlas
    assert (
        main(
            [
                "search",
                query,
                "--atlas",
                str(index),
                "--mode",
                mode,
                "--path",
                "python/catalog.py",
                "--context",
                "2",
                "--format",
                "html",
            ]
        )
        == 0
    )
    output = capsys.readouterr()
    page = _SearchPage()
    page.feed(output.out)

    assert output.err == ""
    assert output.out.lower().startswith("<!doctype html>")
    assert "&lt;&amp;&gt;" in output.out
    assert "商品" in output.out
    assert f"python/catalog.py:{match_line}" in output.out
    assert f"#result-1-L{match_line}" in page.hrefs
    assert len(page.identifiers) == len(set(page.identifiers))
    assert all(
        href[1:] in page.identifiers for href in page.hrefs if href.startswith("#")
    )
    source = mixed_search_atlas.parent / "project" / "python" / "catalog.py"
    assert f"{source.as_uri()}#L{match_line}" in page.hrefs
    assert page.assets == []


@pytest.mark.parametrize(
    ("mode", "query"),
    [("symbol", "build_catalog"), ("text", "literal-only-83a70")],
)
def test_search_html_export_creates_parent_directories(
    mixed_search_atlas: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    mode: str,
    query: str,
) -> None:
    destination = tmp_path / "reports" / mode / "search.html"
    assert (
        main(
            [
                "search",
                query,
                "--atlas",
                str(mixed_search_atlas),
                "--mode",
                mode,
                "--format",
                "html",
                "--output",
                str(destination),
            ]
        )
        == 0
    )
    output = capsys.readouterr()
    rendered = destination.read_text(encoding="utf-8")

    assert str(destination) in output.out
    assert "<!doctype html>" not in output.out.lower()
    assert output.err == ""
    assert rendered.lower().startswith("<!doctype html>")
    assert "python/catalog.py" in rendered
    assert "rust/src/lib.rs" in rendered
    assert "&lt;&amp;&gt;" in rendered
