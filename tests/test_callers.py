from __future__ import annotations

from pathlib import Path

from atlas.callers import analyze, render_html, render_text
from codebase_atlas.cli import main

PROJECT = Path(__file__).resolve().parents[1] / "examples" / "callers" / "project"


def test_callers_follows_alias_chain_and_links_call_sites() -> None:
    report = analyze(
        PROJECT,
        symbol="sample_store.pricing.calculate_discount",
        depth=3,
    )

    chain = {
        (edge["depth"], edge["caller"]["qualname"]): edge for edge in report["callers"]
    }
    assert set(chain) == {
        (1, "build_invoice"),
        (2, "submit_order"),
        (3, "checkout_route"),
    }
    assert all(edge["confidence"] == "static" for edge in chain.values())
    assert all(
        edge["callee"]["module"] != "sample_store.reporting" for edge in chain.values()
    )

    direct = chain[(1, "build_invoice")]
    source_uri = (PROJECT / direct["path"]).resolve().as_uri() + f"#L{direct['line']}"
    document = render_html(report, PROJECT)
    assert source_uri in document
    assert f"{direct['path']}:{direct['line']}</button>" in document
    assert 'id="call-site-data"' in document
    assert "location.textContent = `${callSite.path}:${callSite.line}`" in document
    assert direct["source"] in document

    text = render_text(report)
    assert "sample_store/checkout.py" in text
    assert direct["source"] in text

    located = analyze(PROJECT, file="sample_store/pricing.py", line=4, depth=1)
    assert located["symbol"]["module"] == "sample_store.pricing"

    dynamic = analyze(PROJECT, symbol="sample_store.callbacks.invoke")
    callback = next(
        item
        for item in dynamic["unresolved"]
        if item["target"] == "callback" and item["source"] == "callback(subtotal)"
    )
    assert "动态调用" in callback["reason"]
    dynamic_document = render_html(dynamic, PROJECT)
    assert "动态或未解析调用" in dynamic_document
    assert "动态调用" in dynamic_document


def test_local_bindings_do_not_resolve_as_imported_callers(tmp_path: Path) -> None:
    project = tmp_path / "shadowed"
    project.mkdir()
    (project / "target.py").write_text(
        "def render():\n    return 'target'\n", encoding="utf-8"
    )
    (project / "caller.py").write_text(
        "from target import render as alias\n"
        "alias = lambda: None\n"
        "\n"
        "def parameter_shadow(alias):\n    return alias()\n"
        "\n"
        "def local_shadow():\n    alias = lambda: None\n    return alias()\n"
        "\n"
        "def import_rebound():\n"
        "    from target import render as alias\n"
        "    alias = lambda: None\n"
        "    return alias()\n"
        "\n"
        "def local_import():\n"
        "    from target import render as alias\n"
        "    return alias()\n"
        "\n"
        "def module_shadow():\n    return alias()\n"
        "\n"
        "def global_shadow(callback):\n"
        "    global alias\n"
        "    alias = callback\n"
        "    return alias()\n",
        encoding="utf-8",
    )

    report = analyze(project, symbol="target.render", depth=1)

    assert [edge["caller"]["qualname"] for edge in report["callers"]] == [
        "local_import"
    ]
    global_shadow = analyze(project, symbol="caller.global_shadow")
    assert any(
        item["target"] == "alias" and item["source"] == "alias()"
        for item in global_shadow["unresolved"]
    )


def test_nested_scope_bindings_do_not_resolve_as_module_callers(tmp_path: Path) -> None:
    project = tmp_path / "scopes"
    package = project / "demo"
    package.mkdir(parents=True)
    (package / "pricing.py").write_text(
        "def target(value):\n    return value\n", encoding="utf-8"
    )
    (package / "calls.py").write_text(
        "def target(value):\n    return value\n"
        "\n"
        "def comprehension_caller(values):\n"
        "    return [target(value) for target in values]\n"
        "\n"
        "def class_body_caller(callback):\n"
        "    class Inner:\n"
        "        target = callback\n"
        "        result = target(1)\n"
        "    return Inner.result\n"
        "\n"
        "def nonlocal_static_outer():\n"
        "    from .pricing import target as selected\n"
        "    def caller():\n"
        "        nonlocal selected\n"
        "        return selected(1)\n"
        "    return caller\n"
        "\n"
        "def nonlocal_dynamic_outer(callback):\n"
        "    from .pricing import target as selected\n"
        "    def caller():\n"
        "        nonlocal selected\n"
        "        selected = callback\n"
        "        return selected(1)\n"
        "    return caller\n",
        encoding="utf-8",
    )

    module_target = analyze(project, symbol="demo.calls.target")
    assert not {edge["caller"]["qualname"] for edge in module_target["callers"]} & {
        "comprehension_caller",
        "class_body_caller",
    }

    for caller, target, source in (
        ("comprehension_caller", "target", "target(value)"),
        ("class_body_caller", "target", "target(1)"),
    ):
        report = analyze(project, symbol=f"demo.calls.{caller}")
        assert any(
            item["target"] == target and item["source"] == source
            for item in report["unresolved"]
        )

    imported_target = analyze(project, symbol="demo.pricing.target")
    assert [edge["caller"]["qualname"] for edge in imported_target["callers"]] == [
        "nonlocal_static_outer.caller"
    ]
    rebound = analyze(project, symbol="demo.calls.nonlocal_dynamic_outer.caller")
    assert any(
        item["target"] == "selected" and item["source"] == "selected(1)"
        for item in rebound["unresolved"]
    )


def test_callers_cli_prints_call_sites_and_writes_offline_html(
    tmp_path: Path, capsys
) -> None:
    output = tmp_path / "callers.html"

    status = main(
        [
            "callers",
            str(PROJECT),
            "--symbol",
            "sample_store.pricing.calculate_discount",
            "--depth",
            "2",
            "--html",
            str(output),
        ]
    )

    captured = capsys.readouterr()
    assert status == 0
    assert "sample_store/checkout.py" in captured.out
    assert "discount_for_order(subtotal, rate)" in captured.out
    assert "submit_order" in captured.out
    assert "checkout_route" not in captured.out
    assert "已写入离线 HTML 报告" in captured.out
    document = output.read_text(encoding="utf-8")
    edge = analyze(
        PROJECT,
        symbol="sample_store.pricing.calculate_discount",
        depth=1,
    )["callers"][0]
    assert f"{edge['path']}:{edge['line']}" in document
    assert edge["source"] in document


def test_callers_cli_reuses_scan_index_and_reports_no_callers(
    tmp_path: Path, capsys
) -> None:
    project = tmp_path / "indexed-project"
    project.mkdir()
    source = project / "app.py"
    source.write_text(
        "def target():\n"
        "    return 1\n"
        "\n"
        "def caller():\n"
        "    return target()\n"
        "\n"
        "def orphan():\n"
        "    return 2\n",
        encoding="utf-8",
    )
    atlas = tmp_path / "atlas"

    assert main(["scan", str(project), "--out", str(atlas)]) == 0
    capsys.readouterr()

    source.write_text(
        "def target():\n"
        "    return 1\n"
        "\n"
        "def caller():\n"
        "    return 3\n"
        "\n"
        "def orphan():\n"
        "    return 2\n",
        encoding="utf-8",
    )

    assert (
        main(
            [
                "callers",
                str(project),
                "--symbol",
                "app.target",
                "--depth",
                "1",
                "--atlas",
                str(atlas),
            ]
        )
        == 0
    )
    callers_output = capsys.readouterr().out
    assert "第 1 层：app.caller" in callers_output
    assert "调用语句：target()" in callers_output

    assert (
        main(
            [
                "callers",
                str(project),
                "--symbol",
                "app.orphan",
                "--depth",
                "1",
                "--atlas",
                str(atlas),
            ]
        )
        == 0
    )
    assert "未发现可静态解析的调用者。" in capsys.readouterr().out
