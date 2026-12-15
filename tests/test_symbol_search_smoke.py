from __future__ import annotations

import json
import re
import select
import subprocess
import sys
import urllib.request
from pathlib import Path


def test_repository_index_searches_from_cli_and_served_reader(tmp_path: Path) -> None:
    repository = Path(__file__).parents[1]
    atlas_dir = tmp_path / "atlas"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "scan",
            str(repository),
            "--out",
            str(atlas_dir),
        ],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    )

    index = json.loads((atlas_dir / "index.json").read_text(encoding="utf-8"))
    assert not any(".tmp" in Path(module["path"]).parts for module in index["modules"])
    targets = {
        symbol["qualname"]: symbol
        for symbol in index["symbols"]
        if symbol["path"] == "src/codebase_atlas/indexer.py"
    }

    def search(query: str, kind: str) -> str:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "atlas",
                "search",
                query,
                "--atlas",
                str(atlas_dir),
                "--kind",
                kind,
                "--limit",
                "1",
            ],
            cwd=repository,
            check=True,
            capture_output=True,
            text=True,
        )
        assert not result.stderr
        return result.stdout

    for query, kind, label, qualname in (
        ("index_proj", "function", "函数", "index_project"),
        ("_SymbolCollector", "class", "类", "_SymbolCollector"),
        (
            "_SymbolCollector.visit_ClassDef",
            "method",
            "方法",
            "_SymbolCollector.visit_ClassDef",
        ),
    ):
        target = targets[qualname]
        location = f"{target['path']}:{target['lineno']}"
        output = search(query, kind)
        assert output.splitlines()[0] == f"{label}  {qualname}  {location}"
        declaration = target["source"].splitlines()[0]
        source_lines = (
            (repository / target["path"]).read_text(encoding="utf-8").splitlines()
        )
        assert declaration == source_lines[target["lineno"] - 1]
        assert re.search(
            rf"^\s+{target['lineno']} \| {re.escape(declaration)}$",
            output,
            re.MULTILINE,
        )

    assert search("index_proj", "class").strip() == (
        "没有找到与“index_proj”匹配的符号或文件。"
    )
    missing_query = "atlas_symbol_search_no_such_symbol_8f0967e6"
    assert search(missing_query, "function").strip() == (
        f"没有找到与“{missing_query}”匹配的符号或文件。"
    )

    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "atlas",
            "serve",
            str(atlas_dir),
            "--port",
            "0",
        ],
        cwd=repository,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert server.stdout is not None
        ready, _, _ = select.select([server.stdout], [], [], 10)
        assert ready, "Atlas reader did not start"
        startup = server.stdout.readline()
        address = re.search(r"http://127\.0\.0\.1:(\d+)", startup)
        assert address, startup
        base_url = address.group(0)

        with urllib.request.urlopen(base_url, timeout=5) as response:
            page = response.read().decode("utf-8")
        with urllib.request.urlopen(f"{base_url}/index.json", timeout=5) as response:
            served_index = json.load(response)
        with urllib.request.urlopen(f"{base_url}/app.js", timeout=5) as response:
            app = response.read().decode("utf-8")

        assert 'id="search-input"' in page
        assert 'id="search-results"' in page
        assert 'id="kind-filter"' in page
        target = targets["index_project"]
        served_target = next(
            symbol
            for symbol in served_index["symbols"]
            if symbol["name"] == "index_project"
            and symbol["path"] == "src/codebase_atlas/indexer.py"
        )
        assert served_target == target
        assert (
            "${item.path}:${record.type === 'module' ? record.line : item.lineno}"
            in app
        )
        assert (
            "navigateToLocation(item.path, record.type === 'module' ? record.line : item.lineno"
            in app
        )
        assert "selectSymbol(symbol)" in app
        assert "renderSource(symbol)" in app
        assert "focusSourceLine(line)" in app
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=5)
