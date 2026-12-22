from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def test_atlas_change_impact_smoke_runs_from_any_directory(tmp_path: Path) -> None:
    repository = Path(__file__).resolve().parents[1]
    temporary_root = tmp_path / "temporary"
    temporary_root.mkdir()
    environment = os.environ.copy()
    environment["TMPDIR"] = str(temporary_root)
    environment.pop("PYTHONPATH", None)

    result = subprocess.run(
        [sys.executable, str(repository / "scripts" / "smoke_atlas_change_impact.py")],
        cwd=tmp_path,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )

    assert "Atlas 改动影响冒烟通过" in result.stdout
    assert not result.stderr
    assert not list(temporary_root.iterdir())
