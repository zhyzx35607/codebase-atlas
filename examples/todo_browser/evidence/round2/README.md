# Round 2 browser smoke

The source checkout was `psf/requests` at commit `b25c87d7cb8d6a18a37fa12442b5f883f9e41741`. The CLI indexed 36 modules and 791 symbols, then produced an offline HTML page with four TODO entries. The saved CLI output is in [cli-scan.stdout](cli-scan.stdout) and [cli-browser.stdout](cli-browser.stdout). [browser-smoke.stdout](browser-smoke.stdout) records the complete browser run.

From the workspace root, reproduce the scan and HTML generation with:

```sh
SOURCE=.tmp/todo-browser-round2/repository-requests
ATLAS=.tmp/todo-browser-round2/requests-atlas
HTML=.tmp/todo-browser-round2/requests-todo-browser.html

PYTHONPATH=src python3 -m codebase_atlas scan "$SOURCE" --out "$ATLAS"
PYTHONPATH=src python3 -m codebase_atlas todo-browser "$SOURCE" \
  --atlas "$ATLAS" --tag TODO --format table --html "$HTML"
```

The offline browser run used Playwright 1.66.0 and Chromium 159.0.8154.6. Set `PLAYWRIGHT_PYTHON` and `CHROMIUM_EXECUTABLE` to local executable paths, then run:

```sh
EVIDENCE=examples/todo_browser/evidence/round2
"$PLAYWRIGHT_PYTHON" "$EVIDENCE/browser_smoke.py" \
  --html .tmp/todo-browser-round2/requests-todo-browser.html \
  --source-root .tmp/todo-browser-round2/repository-requests \
  --output-dir "$EVIDENCE" \
  --chromium "$CHROMIUM_EXECUTABLE"
```

The browser verified 4 TODO rows, 2 `src/requests` rows, 1 `3.0.0` keyword match, and 1 combined marker/path/keyword result. It exported that current result to [todo-list.md](todo-list.md). The two source links opened and highlighted `src/requests/adapters.py:663` and `src/requests/hooks.py:19`, with five adjacent lines checked against the checkout for each location. [browser-checks.json](browser-checks.json) records the counts, checked source context, browser version, and the sanitized local-only request. Screenshots are [filtered-results.png](filtered-results.png), [source-adapters-663.png](source-adapters-663.png), and [source-hooks-19.png](source-hooks-19.png).

All four entries in this Requests snapshot use the TODO marker. The browser marker filter was exercised with TODO. Mixed-marker filtering remains covered by the focused CLI test fixture.

Sensitive-information and desensitization scan commands and results are saved in [sensitive-scan.txt](sensitive-scan.txt).
