# Codebase Atlas

Codebase Atlas builds a clickable map of a Python repository on your machine. It indexes modules, classes, functions, imports, statically resolvable references, and statically discoverable FastAPI and Flask routes. The local browser explorer supports search, source navigation, dependencies, and likely change impact.

The scan uses Python's AST and writes a self-contained index to the output directory. Repository code is not uploaded.

## Quickstart

Install uv and Python 3.10 or newer. From this repository, install the project and scan a Python project:

```sh
uv sync
uv run codebase-atlas scan ./project --out .atlas
uv run codebase-atlas serve .atlas
```

Open the local address printed by `serve`. Search for a symbol or endpoint, select it to view its source, and use the dependency and impact views to follow related code. Impact includes direct module importers and resolved callers. Unresolved and heuristic references are identified separately from established static references.

## Explore architecture diagrams

`scan` builds a package-clustered dependency graph from resolved imports and static cross-module calls. Select a package in the explorer to include its nested packages, then click a module to highlight its dependencies and inspect its indexed symbol source. The diagram is also written as Mermaid, SVG, and a self-contained HTML file.

Try the scan-to-diagram smoke path with the bundled shop repository:

```sh
uv run atlas scan examples/architecture_demo --out /tmp/atlas-architecture-demo
uv run atlas diagram /tmp/atlas-architecture-demo --format html
```

Open `/tmp/atlas-architecture-demo/architecture.html`, click `atlas_shop.api`, then choose `checkout` in the source inspector to view its source at `api.py:4`. The same scan output contains `architecture.svg` and `architecture.mmd`. Export another diagram from an existing index with a package filter:

```sh
uv run atlas diagram /tmp/atlas-architecture-demo --package atlas_shop.domain --format svg --out /tmp/domain.svg
uv run atlas diagram /tmp/atlas-architecture-demo --format mermaid --out /tmp/architecture.mmd
```

## Explore Git history

Create a small local Git repository with three commits, then index and serve it:

```sh
sh examples/history_fixture/setup_git.sh
uv run atlas scan examples/history_fixture/repository --out examples/history_fixture/repository/.atlas
uv run atlas serve examples/history_fixture/repository/.atlas
```

Search for `price_for` in the browser and select it. Its history panel links to each commit, shows the other files changed in that commit, and renders the local diff. The blame panel attributes the selected source lines to their commits. Select a commit to inspect its changed-file list and diff.

The same history is available in the terminal. These commands show the symbol's commits, the ownership of line 8, and the latest commit's diff:

```sh
uv run atlas history symbol price_for --repo examples/history_fixture/repository --atlas examples/history_fixture/repository/.atlas
uv run atlas history blame src/catalog.py --repo examples/history_fixture/repository --line 8
uv run atlas history commit HEAD --repo examples/history_fixture/repository
```

Add `--json` to any history command for machine-readable output. Run the setup script once per fixture directory. To recreate the history, remove the generated `repository` directory and run the script again.

## Explore HTTP routes

`routes` prints a project's discovered endpoints in the terminal. Add `--json` for machine-readable output. The route list includes the HTTP methods, path, handler location, and literal router or blueprint prefixes. Dynamic path expressions are marked unresolved. In the browser, open Routes, search for an endpoint, select its handler to open the source, then follow its local callees.

The examples use FastAPI and Flask without adding either framework to Atlas's dependencies. Install their runtime dependencies into the temporary directory and start FastAPI from the repository root:

```sh
python3 -m venv "${TMPDIR:-/tmp}/venv"
"${TMPDIR:-/tmp}/venv/bin/pip" install fastapi uvicorn flask
PYTHONPATH=examples "${TMPDIR:-/tmp}/venv/bin/uvicorn" fastapi_example.main:app --host 127.0.0.1 --port 8101
```

In another terminal, send a real request, list the indexed route, and create an index for browser navigation:

```sh
curl -i http://127.0.0.1:8101/api/items/42
uv run atlas routes examples/fastapi_example
uv run atlas routes examples/fastapi_example --json
uv run atlas scan examples/fastapi_example --out .atlas
uv run atlas serve .atlas
```

The request returns the item from `fastapi_example.main.get_item`, which calls `fastapi_example.catalog.lookup_item`. In the browser, open Routes, search for `/api/items/{item_id}`, and select `get_item` to view its source. Select `lookup_item` in the local-callees list to open the helper source.

To try Flask, stop FastAPI and run the Flask app instead:

```sh
PYTHONPATH=examples "${TMPDIR:-/tmp}/venv/bin/python" -m flask --app flask_example.app run --host 127.0.0.1 --port 8102
```

Then request and explore its endpoint:

```sh
curl -i http://127.0.0.1:8102/api/items/42
uv run atlas routes examples/flask_example
uv run atlas scan examples/flask_example --out .atlas
uv run atlas serve .atlas
```

The Flask request is handled by `flask_example.app.get_item`, which calls `flask_example.catalog.lookup_item`. Its blueprint registration adds the `/api` prefix.

For the focused endpoint explorer example, run the synthetic FastAPI app and inspect its `/api/orders` handler:

```sh
python3 -m venv "${TMPDIR:-/tmp}/venv"
"${TMPDIR:-/tmp}/venv/bin/pip" install fastapi uvicorn
PYTHONPATH=examples/endpoint_explorer "${TMPDIR:-/tmp}/venv/bin/uvicorn" app.main:app --host 127.0.0.1 --port 8103
```

In another terminal, send a request and trace the indexed endpoint in the CLI or browser:

```sh
curl -i http://127.0.0.1:8103/api/orders
uv run python -m atlas.endpoint_explorer list examples/endpoint_explorer/app --format json
uv run python -m atlas.endpoint_explorer show examples/endpoint_explorer/app --method GET --path /api/orders
uv run atlas scan examples/endpoint_explorer/app --out .atlas
uv run atlas serve .atlas
```

The handler is `main.list_orders`, which calls `orders.fetch_orders`. The browser route view opens both indexed symbols in the source viewer.

The included mini shop remains available for exploring module and symbol relationships:

```sh
uv run codebase-atlas scan examples/mini_shop --out .atlas
uv run codebase-atlas serve .atlas
```

The explorer stays local to the machine running it. The generated index contains source excerpts for navigation, so keep the output directory private when the repository is private.

## Trace a configuration setting

The configuration explorer collects example definitions, explicit defaults, and code reads for the same setting. It recognizes Python `os.getenv("NAME")`, `os.environ.get("NAME")`, and `os.environ["NAME"]` reads, including imports aliased as `os`, `getenv`, or `environ`. It also recognizes TypeScript `process.env.NAME` references, exact keys in `.env.example` files, and directly named YAML or TOML keys. Nearby comments are included with each result. Values that look secret are masked in the exported HTML.

Scan the bundled sample project and open the report:

```sh
uv run python -m atlas.config_explorer scan examples/config_explorer/project --html /tmp/atlas-config.html
```

Open `/tmp/atlas-config.html` in a browser. In the self-contained **Configuration** view, search for `DATABASE_URL`. Select the `.env.example` result to view its example definition, then select the Python and TypeScript results to open their source locations. The report also shows the explicit Python fallback and matching YAML and TOML settings. The example values are placeholders, and secret-looking values are masked in the report.

The bundled project is intentionally small and demonstrates each supported reference pattern in isolation. YAML and TOML matching uses directly named keys such as `DATABASE_URL`; arbitrary expressions, dynamically constructed keys, and indirect configuration loaders are not resolved.

## Review a pull request

`review` compares two committed Git trees and ranks changed Python symbols by their callers, imports, public entry points, and nearby tests. It reads both revisions directly, so you can compare any two branches, tags, or commit IDs with your current checkout in place. Deleted symbols use the base revision's callers and source locations.

To try the sample shop, create its local fixture branches and inspect the same diff that Atlas will analyze.

```sh
sh examples/sample-project/setup_git.sh
git -C examples/sample-project diff --stat main feature
uv run codebase-atlas review --repo examples/sample-project --base main --head feature --html /tmp/review.html
```

Open `/tmp/review.html`, select `checkout` in **Changed files**, then follow `sample_shop.api.place_order` to the line that calls it. Atlas also lists `tests/test_checkout.py` as a nearby test. A nearby test is a review lead based on file naming or calls. The command prints the checklist in the terminal. Add `--markdown /tmp/review.md` to the same command to save a copy for a pull request.

## Development

```sh
uv sync --dev
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv build
```
