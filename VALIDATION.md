# Validation record

Checked 2026-12-09 for Git history view.

- `PYTHONPATH=.:src pytest -q` passed (59 tests). `ruff check .` and `ruff format --check .` passed.
- Followed `examples/history_view/README.md`: `setup_git.sh` created the three-commit Chinese fixture, the scan indexed 2 modules and 3 symbols, and file (`src/catalog.py`) and function (`price_for`) history queries each returned all three commits.
- Read both generated offline HTML reports and verified the three commit subjects, `src/catalog.py` source location, `price_for` symbol, and expandable diff sections. Removed the generated fixture repository after checking it.
- `PYTHONPATH=.:src python3 scripts/smoke_env_guide.py` passed its environment-value isolation check. `gitleaks detect --source . --redact` scanned 2 commits and found no leaks.

Checked 2026-12-09 for Git change-impact analysis.

- Reproduce the end-to-end Git scenario with `uv run --frozen pytest -q tests/test_change_impact.py`. It creates a temporary real Git repository, commits `pricing.calculate_discount` and its `checkout.build_invoice` caller, changes the discount from 10% to 20%, then invokes `python -m atlas change-impact --repo <repo> --base <base> --head <head> --html <report>`. The test asserts the changed function at `src/pricing.py:1`, direct caller at `src/checkout.py:4`, `pricing` and `checkout` module summaries, and the HTML caller-source anchor and source positions. Result: 3 passed.
- The documented console entry was also exercised with `uv run --frozen atlas change-impact --repo <temporary-repository> --base <base> --head <head> --html <report>`. Terminal and HTML output confirmed the same function, caller, module summaries, and source anchor. `uv run --frozen atlas change-impact --help` exited successfully and showed the same `--repo`, `--base`/`--working-tree`, `--head`, repeatable `--file`, and `--html` options used in the [README usage](README.md#查看-git-改动影响); `pyproject.toml` maps the `atlas` command to `codebase_atlas.cli:main`.
- `uv run --frozen pytest -q` passed (53 tests). `uv run --frozen ruff check .`, `uv run --frozen ruff format --check .`, and `uv build` passed.
- `uv run --frozen python scripts/smoke_env_guide.py` passed its environment-value isolation check. Gitleaks scan of the staged changes found no leaks.

Checked 2026-12-09 for the dead-code candidates review.

- `ruff check .` passed and `ruff format --check .` confirmed all 176 Python files are formatted.
- The editable CLI installation in `/tmp/atlas-dc-round2-venv` passed `examples/dead_code_candidates/smoke.py`. The CSV/HTML checks excluded `normalize_name` and `startup_label`, listed `legacy_cache_key` and the `plugin_hook` public entry with the `__all__ 公开导出` flag, and verified both source paths, definition lines, and HTML source anchors.
- `python3 scripts/smoke_env_guide.py` passed its environment-value isolation check. Gitleaks scan of the staged changes found no leaks.

Checked 2026-12-08 for the callers feature.

- `uv run pytest -q` passed (44 tests); Ruff lint and format checks passed, and `uv build` produced the source archive and wheel. `uv run python examples/callers/smoke.py` passed against the installed `.venv/bin/atlas` CLI; the runnable sample app printed `900`.
- `python3 scripts/smoke_env_guide.py` passed its environment-value isolation check. Gitleaks scans of the callers example and staged diff found no leaks.

Checked 2026-12-03.

- `uv build` produced the source archive and wheel; `uv run pytest -q` passed (2 tests).
- Installed-wheel self-scan of this repository indexed 11 modules and 45 symbols.
- Chromium smoke check of the installed package's served index passed: searching for `scan` opened its source excerpt; impact showed importer `src.codebase_atlas.cli` and caller `main`; the module map rendered 8 resolved and 20 unresolved import edges and navigated from `src.codebase_atlas.indexer` to `scan`. No browser page errors occurred.
- A credential-pattern scan of tracked files and the generated self-index found no private keys, common provider tokens, credential assignments, or credential-bearing URLs. No dedicated desensitization scan is configured for this repository.
