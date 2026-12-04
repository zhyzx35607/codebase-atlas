import subprocess
import sys
from pathlib import Path

from atlas.impact_explorer import analyze


def test_impact_example_cli_reports_route_callers_and_callees() -> None:
    repository = Path(__file__).parents[1]
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "impact",
            "examples/impact_explorer/sample_app",
            "--symbol",
            "CheckoutService",
            "--depth",
            "2",
        ],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    )
    report = result.stdout

    assert "## Callers" in report
    assert "checkout_endpoint" in report
    assert "## Callees" in report
    assert "reserve_stock" in report and "calculate_total" in report
    assert "## Affected routes" in report and "POST /checkout" in report
    assert "## Related tests" in report and "tests/test_checkout.py" in report
    assert "](" in report  # report entries link back to indexed source locations


def test_impact_traversal_respects_depth(tmp_path: Path) -> None:
    project = tmp_path / "chain"
    project.mkdir()
    (project / "flow.py").write_text(
        "def entry():\n    return middle()\n\n"
        "def middle():\n    return selected()\n\n"
        "def selected():\n    return 1\n",
        encoding="utf-8",
    )

    one_hop = analyze(project, "selected", depth=1, direction="incoming")
    two_hops = analyze(project, "selected", depth=2, direction="incoming")

    assert [item["name"] for item in one_hop["callers"]] == ["middle"]
    assert [item["name"] for item in two_hops["callers"]] == ["middle", "entry"]
    assert {item["depth"] for item in two_hops["callers"]} == {1, 2}


def test_impact_resolves_configuration_references(tmp_path: Path) -> None:
    project = tmp_path / "configured"
    project.mkdir()
    (project / "settings.py").write_text('API_PATH = "/checkout"\n', encoding="utf-8")
    (project / "routes.py").write_text(
        "from fastapi import FastAPI\nfrom .settings import API_PATH\n"
        "app = FastAPI()\n\n@app.get(API_PATH)\ndef checkout():\n    return API_PATH\n",
        encoding="utf-8",
    )

    report = analyze(project, "API_PATH", depth=1, direction="incoming")

    assert report["symbol"]["kind"] == "config"
    assert any(item["name"] == "checkout" for item in report["callers"])
    assert report["affected_routes"][0]["handler"] == "checkout"


def test_impact_filters_changed_callers_by_package_type_and_kind(
    tmp_path: Path,
) -> None:
    project = tmp_path / "repository"
    package = project / "shop"
    package.mkdir(parents=True)
    target = package / "core.py"
    caller = package / "api.py"
    target.write_text("def selected():\n    return 1\n", encoding="utf-8")
    caller.write_text(
        "from .core import selected\n\ndef caller():\n    return selected()\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "--quiet", project], check=True)
    subprocess.run(["git", "-C", project, "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            project,
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@localhost",
            "commit",
            "--quiet",
            "-m",
            "baseline",
        ],
        check=True,
    )
    caller.write_text(
        caller.read_text(encoding="utf-8") + "# changed\n", encoding="utf-8"
    )

    report = analyze(
        project,
        "selected",
        depth=1,
        direction="incoming",
        package="shop",
        file_type="py",
        kind="function",
        changed="changed",
    )

    assert [item["name"] for item in report["callers"]] == ["caller"]
    assert report["callers"][0]["change_status"] == "M"
    assert (
        analyze(project, "selected", depth=1, direction="incoming", kind="class")[
            "callers"
        ]
        == []
    )
