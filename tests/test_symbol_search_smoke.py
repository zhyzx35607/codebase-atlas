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
    assert not any(
        ".tmp" in Path(module["path"]).parts for module in index["modules"]
    )
    target = next(
        symbol
        for symbol in index["symbols"]
        if symbol["name"] == "index_project"
        and symbol["path"] == "src/codebase_atlas/indexer.py"
    )
    location = f"{target['path']}:{target['lineno']}"

    search = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "search",
            "index_proj",
            "--atlas",
            str(atlas_dir),
            "--kind",
            "function",
        ],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "函数" in search.stdout
    assert "index_project" in search.stdout
    assert location in search.stdout

    class_search = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "search",
            "index_proj",
            "--atlas",
            str(atlas_dir),
            "--kind",
            "class",
        ],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "index_project" not in class_search.stdout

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
        served_target = next(
            symbol
            for symbol in served_index["symbols"]
            if symbol["name"] == "index_project"
            and symbol["path"] == "src/codebase_atlas/indexer.py"
        )
        assert f"{served_target['path']}:{served_target['lineno']}" == location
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
