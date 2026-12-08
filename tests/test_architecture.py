"""Exercise diagrams using real indexed Python repositories."""

from pathlib import Path
from xml.etree import ElementTree

from codebase_atlas.architecture import build_graph, filter_graph
from codebase_atlas.indexer import index_project


def test_shop_graph_combines_imports_and_calls() -> None:
    example = Path(__file__).parents[1] / "examples" / "mini_shop"
    index = index_project(example)
    graph = build_graph(index)
    assert len(graph["nodes"]) == len(index["modules"]) == 6
    assert graph["clusters"] == [
        {
            "id": "mini_shop",
            "name": "mini_shop",
            "nodes": sorted(module["id"] for module in index["modules"]),
        }
    ]
    dependencies = {(edge["source"], edge["target"]): edge for edge in graph["edges"]}
    assert len(dependencies) == len(graph["edges"]) == 5
    checkout = dependencies["mini_shop.checkout", "mini_shop.catalog"]
    assert checkout["kinds"] == ["call", "import"]
    assert checkout["count"] == 2
    assert all(source != target for source, target in dependencies)
    catalog = next(node for node in graph["nodes"] if node["id"] == "mini_shop.catalog")
    assert any(
        symbol["name"] == "get_product" and "lookup_stock(sku)" in symbol["source"]
        for symbol in catalog["symbols"]
    )
    assert graph == build_graph({**index, "modules": list(reversed(index["modules"]))})


def test_package_filter_keeps_descendants_and_only_visible_edges(
    tmp_path: Path,
) -> None:
    for package in ("app", "app/nested", "apple"):
        directory = tmp_path / package
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "app" / "__init__.py").write_text(
        "ORIGIN = 'indexed module source'\n", encoding="utf-8"
    )
    (tmp_path / "app" / "api.py").write_text(
        "from .nested.worker import work\nimport external_library\nfrom apple import leaf\ndef run():\n    return work()\n",
        encoding="utf-8",
    )
    (tmp_path / "app" / "nested" / "worker.py").write_text(
        "def work():\n    return 1\n", encoding="utf-8"
    )
    (tmp_path / "apple" / "leaf.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "main.py").write_text(
        "from app.api import run\nrun()\n", encoding="utf-8"
    )
    graph = build_graph(index_project(tmp_path))
    app_package = next(node for node in graph["nodes"] if node["id"] == "app")
    assert app_package["source"] == "ORIGIN = 'indexed module source'\n"
    assert (
        next(node for node in graph["nodes"] if node["id"] == "main")["package"]
        == "(root)"
    )
    main_edge = next(edge for edge in graph["edges"] if edge["source"] == "main")
    assert main_edge == {
        "source": "main",
        "target": "app.api",
        "kinds": ["call", "import"],
        "count": 2,
    }
    selected = filter_graph(graph, ["app"])
    assert {node["id"] for node in selected["nodes"]} == {
        "app",
        "app.api",
        "app.nested",
        "app.nested.worker",
    }
    assert [(edge["source"], edge["target"]) for edge in selected["edges"]] == [
        ("app.api", "app.nested.worker")
    ]
    assert filter_graph(graph, ["missing"])["nodes"] == []
    assert filter_graph(graph, ["app.nested"])["edges"] == []
    assert selected == build_graph(index_project(tmp_path), ["app"])


def test_mermaid_export_preserves_clusters_and_dependency_direction() -> None:
    from codebase_atlas.architecture.render import render_mermaid, render_svg

    graph = build_graph(
        index_project(Path(__file__).parents[1] / "examples" / "mini_shop")
    )
    mermaid = render_mermaid(graph)
    assert mermaid.startswith("flowchart")
    assert "subgraph" in mermaid and "mini_shop" in mermaid
    assert mermaid.count("-->") == len(graph["edges"])
    assert "click " not in mermaid
    assert all(node["name"] in mermaid for node in graph["nodes"])
    svg = render_svg(graph)
    ElementTree.fromstring(svg)
    assert '<g class="diagram-node"' in svg
    assert '<a class="diagram-node"' not in svg
    assert render_mermaid(filter_graph(graph, ["missing"])).count("-->") == 0


def test_directory_and_language_filters_intersect() -> None:
    root = Path(__file__).parents[1] / "examples" / "architecture_demo"
    graph = build_graph(index_project(root))
    selected = filter_graph(
        graph, directories=["atlas_shop/domain"], languages=["python"]
    )
    assert {node["path"] for node in selected["nodes"]} == {
        "atlas_shop/domain/__init__.py",
        "atlas_shop/domain/orders.py",
    }
    visible = {node["id"] for node in selected["nodes"]}
    assert all(
        edge["source"] in visible and edge["target"] in visible
        for edge in selected["edges"]
    )
    assert filter_graph(graph, directories=["atlas_shop/do"])["nodes"] == []
    assert filter_graph(graph, languages=["rust"])["nodes"] == []
