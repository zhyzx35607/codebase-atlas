from __future__ import annotations

from pathlib import Path

from atlas.callers import analyze, render_text


def test_direct_callers_include_module_level_call_sites(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "pricing.py").write_text(
        "def target(value):\n    return value\n",
        encoding="utf-8",
    )
    (project / "checkout.py").write_text(
        "from pricing import target\n"
        "target(1)\n"
        "target(2)\n"
        "\n"
        "def function_caller(value):\n"
        "    return target(value)\n",
        encoding="utf-8",
    )

    report = analyze(project, symbol="pricing.target", depth=1)

    module_edges = [
        edge for edge in report["callers"] if edge["caller"]["qualname"] == "<module>"
    ]
    function_edges = [
        edge
        for edge in report["callers"]
        if edge["caller"]["qualname"] == "function_caller"
    ]
    assert [(edge["line"], edge["source"]) for edge in module_edges] == [
        (2, "target(1)"),
        (3, "target(2)"),
    ]
    assert len(function_edges) == 1
    assert function_edges[0]["line"] == 6
    assert function_edges[0]["source"] == "target(value)"
    assert all(edge["depth"] == 1 for edge in report["callers"])

    module_caller = module_edges[0]["caller"]
    assert module_caller["id"] == module_caller["module"]
    assert module_caller["path"] == "checkout.py"

    rendered = render_text(report)
    assert f"{module_caller['module']}.<module>" in rendered
    assert "checkout.py:2" in rendered
    assert "target(1)" in rendered
