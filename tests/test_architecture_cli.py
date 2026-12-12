import json
import shlex
from pathlib import Path

import pytest

from codebase_atlas.cli import main


def test_scan_and_diagram_exports_are_cli_ready(tmp_path, capsys):
    project = tmp_path / "shop"
    (project / "shop").mkdir(parents=True)
    (project / "shop" / "__init__.py").write_text("", encoding="utf-8")
    (project / "shop" / "api.py").write_text(
        "from shop.catalog import lookup\n\ndef item():\n    return lookup()\n",
        encoding="utf-8",
    )
    (project / "shop" / "catalog.py").write_text(
        "def lookup():\n    return {'name': 'Atlas'}\n", encoding="utf-8"
    )
    atlas = tmp_path / "atlas reader's output"

    assert main(["scan", str(project), "--out", str(atlas)]) == 0
    scan_output = capsys.readouterr().out
    next_step = next(
        line for line in scan_output.splitlines() if line.startswith("下一步：")
    )
    assert shlex.split(next_step.removeprefix("下一步：")) == [
        "atlas",
        "serve",
        str(atlas.resolve()),
    ]
    index = json.loads((atlas / "index.json").read_text(encoding="utf-8"))
    assert len(index["architecture"]["edges"]) == 1
    assert all(
        (atlas / f"architecture.{suffix}").is_file()
        for suffix in ("html", "svg", "mmd")
    )
    scanned_html = (atlas / "architecture.html").read_text(encoding="utf-8")
    assert '"source_root": "../shop"' in scanned_html

    for suffix, format_name in (("mmd", "mermaid"), ("svg", "svg"), ("html", "html")):
        output = tmp_path / f"filtered.{suffix}"
        assert (
            main(
                [
                    "diagram",
                    str(atlas),
                    "--package",
                    "shop",
                    "--format",
                    format_name,
                    "--out",
                    str(output),
                ]
            )
            == 0
        )
        rendered = output.read_text(encoding="utf-8")
        if format_name == "html":
            assert "<script src=" not in rendered and 'href="https://' not in rendered
            assert "lookup" in rendered
            assert "def item():" in rendered
            assert '"source_root": "shop"' in rendered
        else:
            assert "api" in rendered


@pytest.mark.parametrize(
    ("fixture", "language"),
    [
        ("architecture_demo", "python"),
        ("impact_report/sample_app/rust", "rust"),
    ],
)
def test_graph_exports_real_fixtures(tmp_path, capsys, fixture, language):
    root = Path(__file__).parents[1] / "examples" / fixture
    json_output = tmp_path / "graph.json"
    html_output = tmp_path / "reports" / "graph.html"
    assert (
        main(
            [
                "graph",
                "--root",
                str(root),
                "--json",
                str(json_output),
                "--html",
                str(html_output),
            ]
        )
        == 0
    )
    summary = capsys.readouterr().out
    assert "模块依赖图：" in summary and "离线 HTML：" in summary
    graph = json.loads(json_output.read_text(encoding="utf-8"))
    assert graph["nodes"]
    assert {node["language"] for node in graph["nodes"]} == {language}
    assert all((root / node["path"]).is_file() for node in graph["nodes"])
    if language == "rust":
        assert graph["edges"] == [
            {
                "source": "rust",
                "target": "rust.discount",
                "kinds": ["call", "import"],
                "count": 2,
            }
        ]
        assert {node["relationship_count"] for node in graph["nodes"]} == {1}
    rendered = html_output.read_text(encoding="utf-8")
    embedded = json.loads(
        rendered.split('<script id="diagram-data" type="application/json">', 1)[
            1
        ].split("</script>", 1)[0]
    )
    assert (html_output.parent / embedded.pop("source_root")).resolve() == root
    assert embedded == graph
    assert all(
        f'id="{control}"' in rendered
        for control in (
            "package-filter",
            "directory-filter",
            "language-filter",
            "source-link",
        )
    )
    assert "<script src=" not in rendered and 'href="https://' not in rendered


@pytest.mark.parametrize("arguments", [["--help"], ["graph", "--help"]])
def test_cli_help_uses_simplified_chinese(arguments, capsys):
    with pytest.raises(SystemExit) as result:
        main(arguments)
    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "用法：" in help_text and "选项：" in help_text
    assert "显示此帮助信息并退出" in help_text
    assert "usage:" not in help_text and "options:" not in help_text
