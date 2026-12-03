import json

from codebase_atlas.cli import main


def test_scan_and_diagram_exports_are_cli_ready(tmp_path):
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
    atlas = tmp_path / "atlas"

    assert main(["scan", str(project), "--out", str(atlas)]) == 0
    index = json.loads((atlas / "index.json").read_text(encoding="utf-8"))
    assert len(index["architecture"]["edges"]) == 1
    assert all(
        (atlas / f"architecture.{suffix}").is_file()
        for suffix in ("html", "svg", "mmd")
    )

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
        else:
            assert "api" in rendered
