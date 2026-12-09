# Validation record

Checked 2026-12-09 for Git change-impact analysis.

- A temporary real Git repository with committed `main` and `feature` branches changed `src/pricing.py` from a 10% to a 20% discount while `src/checkout.py` called the changed function. `PYTHONPATH=src python3 -m atlas change-impact --repo <temporary-repository> --base main --head feature --html <branch-report.html>` passed. Terminal and HTML checks showed `calculate_discount` at `src/pricing.py:1`, caller `checkout.build_invoice` at `src/checkout.py:4`, and module paths for `pricing` and `checkout`.
- In the same repository, the working tree changed the discount to 30% and added untracked `src/inventory.py`. `PYTHONPATH=src python3 -m atlas change-impact --repo <temporary-repository> --working-tree --html <worktree-report.html>` passed. Terminal and HTML checks showed the modified and untracked source files, the same caller at `src/checkout.py:4`, and summaries for `pricing`, `checkout`, and `inventory`.
- `uv run --frozen pytest -q tests/test_change_impact.py` passed (3 tests), and `uv run --frozen pytest -q` passed (53 tests). `uv run --frozen ruff check .`, `uv run --frozen ruff format --check .`, and `uv build` passed.
- `python3 scripts/smoke_env_guide.py` passed its environment-value isolation check. Gitleaks scan of the staged changes found no leaks.

Checked 2026-12-08 for the callers feature.

- `uv run pytest -q` passed (44 tests); Ruff lint and format checks passed, and `uv build` produced the source archive and wheel. `uv run python examples/callers/smoke.py` passed against the installed `.venv/bin/atlas` CLI; the runnable sample app printed `900`.
- `python3 scripts/smoke_env_guide.py` passed its environment-value isolation check. Gitleaks scans of the callers example and staged diff found no leaks.

Checked 2026-12-03.

- `uv build` produced the source archive and wheel; `uv run pytest -q` passed (2 tests).
- Installed-wheel self-scan of this repository indexed 11 modules and 45 symbols.
- Chromium smoke check of the installed package's served index passed: searching for `scan` opened its source excerpt; impact showed importer `src.codebase_atlas.cli` and caller `main`; the module map rendered 8 resolved and 20 unresolved import edges and navigated from `src.codebase_atlas.indexer` to `scan`. No browser page errors occurred.
- A credential-pattern scan of tracked files and the generated self-index found no private keys, common provider tokens, credential assignments, or credential-bearing URLs. No dedicated desensitization scan is configured for this repository.
