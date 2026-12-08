# Validation record

Checked 2026-12-08 for the callers feature.

- `uv run pytest -q tests/test_callers.py` passed (1 test), `uv run python examples/callers/smoke.py` passed, `ruff check .` passed, and `uv build` produced the source archive and wheel.
- `python3 scripts/smoke_env_guide.py` passed its environment-value isolation check. Gitleaks scans of the working tree and Git history found no leaks.
- After integrating the updated `origin/main`, `uv run pytest -q` reported 34 passed and 3 failed. The three failures are existing route-map expectations, reproduced against the baseline before this change; the callers commit does not modify route-map files.

Checked 2026-12-03.

- `uv build` produced the source archive and wheel; `uv run pytest -q` passed (2 tests).
- Installed-wheel self-scan of this repository indexed 11 modules and 45 symbols.
- Chromium smoke check of the installed package's served index passed: searching for `scan` opened its source excerpt; impact showed importer `src.codebase_atlas.cli` and caller `main`; the module map rendered 8 resolved and 20 unresolved import edges and navigated from `src.codebase_atlas.indexer` to `scan`. No browser page errors occurred.
- A credential-pattern scan of tracked files and the generated self-index found no private keys, common provider tokens, credential assignments, or credential-bearing URLs. No dedicated desensitization scan is configured for this repository.
