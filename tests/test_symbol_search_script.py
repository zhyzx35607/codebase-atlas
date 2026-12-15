from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def test_symbol_search_smoke_script_runs_from_source_checkout(tmp_path: Path) -> None:
    repository = Path(__file__).parents[1]
    temporary_root = tmp_path / "temporary"
    temporary_root.mkdir()
    environment = os.environ.copy()
    environment["TMPDIR"] = str(temporary_root)
    result = subprocess.run(
        [sys.executable, str(repository / "scripts" / "smoke_symbol_search.py")],
        cwd=tmp_path,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert "符号搜索冒烟通过" in result.stdout
    assert not list(temporary_root.iterdir())
