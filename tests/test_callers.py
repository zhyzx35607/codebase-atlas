from __future__ import annotations

from pathlib import Path

from atlas.callers import analyze, render_html, render_text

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
    assert any(
        item["target"] == "callback" and item["source"] == "callback(subtotal)"
        for item in dynamic["unresolved"]
    )
