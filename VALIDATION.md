# Validation record

Checked 2026-12-08 for the callers feature.

- `PATH="$PWD/.venv/bin:$PATH" .venv/bin/python -m pytest -q` passed (44 tests). The callers smoke script passed against the installed `.venv/bin/atlas` CLI, and Ruff lint and format checks passed. `uv build` produced the source archive and wheel.
- `python3 scripts/smoke_env_guide.py` passed its environment-value isolation check. Gitleaks scans of the working tree, current diff, and visible Git history found no leaks. The history scan covered the two commits present in this shallow clone.

Checked 2026-12-03.

- `uv build` produced the source archive and wheel; `uv run pytest -q` passed (2 tests).
- Installed-wheel self-scan of this repository indexed 11 modules and 45 symbols.
- Chromium smoke check of the installed package's served index passed: searching for `scan` opened its source excerpt; impact showed importer `src.codebase_atlas.cli` and caller `main`; the module map rendered 8 resolved and 20 unresolved import edges and navigated from `src.codebase_atlas.indexer` to `scan`. No browser page errors occurred.
- A credential-pattern scan of tracked files and the generated self-index found no private keys, common provider tokens, credential assignments, or credential-bearing URLs. No dedicated desensitization scan is configured for this repository.
