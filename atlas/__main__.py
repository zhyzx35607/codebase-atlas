from __future__ import annotations

import sys
from pathlib import Path

if __name__ == "__main__":
    # Keep `python -m atlas` useful from an uninstalled source checkout.
    _SOURCE = Path(__file__).resolve().parent.parent / "src"
    if (_SOURCE / "codebase_atlas").is_dir():
        sys.path.insert(0, str(_SOURCE))
    from codebase_atlas.entrypoint import main

    raise SystemExit(main())
