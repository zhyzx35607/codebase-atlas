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

`atlas routes` scans a Python project and prints an endpoint table with methods, effective path, framework, handler, source line, and literal prefixes. Use `--json` or `--format markdown` for other output formats. In the explorer, open **Endpoints**, filter by method or path, then select a handler to jump to its source.

Atlas reads route declarations from Python syntax and does not import the application. It supports FastAPI `@app.get(...)`, `@router.get(...)`, and `@app` or `@router.api_route(..., methods=[...])` decorators, routers created with `APIRouter(prefix="...")`, and literal `include_router(..., prefix="...")` mounts. FastAPI's `.get`, `.post`, `.put`, `.delete`, `.options`, `.head`, `.patch`, and `.trace` decorators are recognized. For Flask, it supports `@app.route(...)`, `@blueprint.route(...)`, and the `.get`, `.post`, `.put`, `.delete`, and `.patch` decorators; route methods must be literal values. Blueprints may use `url_prefix="..."` and `register_blueprint(..., url_prefix="...")` mounts. Literal imports, module-level app/router/blueprint objects, simple aliases, and imported routers are supported. A dynamic path or prefix is shown as unresolved with its source expression; Atlas does not execute code to guess its value.

The bundled apps under `examples/http_routes/` use a FastAPI router prefix and a Flask blueprint prefix. Install Atlas and the optional app runtimes into the temporary environment, then run the smoke script. It starts both apps, requests representative endpoints, indexes them with the installed `atlas` executable, serves the real explorer, and opens it in a browser. Press Ctrl+C to stop the apps and explorer.

```sh
UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv" uv sync --dev
"${TMPDIR:-/tmp}/venv/bin/pip" install fastapi uvicorn flask
PATH="${TMPDIR:-/tmp}/venv/bin:$PATH" python3 scripts/smoke-http-routes.py
```

Run the CLI directly against either example, or create an index to explore later:

```sh
UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv" uv run atlas routes examples/http_routes/fastapi_app
UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv" uv run atlas routes examples/http_routes/flask_app --format markdown
UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv" uv run atlas scan examples/http_routes --out /tmp/atlas-http-routes
UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv" uv run atlas serve /tmp/atlas-http-routes
```

### Generate a FastAPI request catalog

`api-catalog` statically analyzes FastAPI route declarations and parameter defaults, then prints a grouped endpoint catalog and writes an editable HTML report with curl examples. Dynamic paths and unknown fields are marked for completion. The report is a source aid and does not import or run the application.

Run the included app in one terminal with FastAPI and Uvicorn installed in the temporary environment:

```sh
python3 -m venv "${TMPDIR:-/tmp}/venv"
"${TMPDIR:-/tmp}/venv/bin/pip" install fastapi uvicorn
PYTHONPATH=examples "${TMPDIR:-/tmp}/venv/bin/uvicorn" api_catalog.main:app --host 127.0.0.1 --port 8103
```

Generate the catalog from another terminal, then copy a curl example from the HTML report to send a request to the running app:

```sh
uv run atlas api-catalog --root examples/api_catalog --base-url http://127.0.0.1:8103
```

The report is written to `examples/api_catalog/api-catalog.html` by default. Use `--html /tmp/api-catalog.html` to choose another report path.

## Explore database models

`database-map` statically reads explicit SQLAlchemy and Django model declarations
without importing application code or connecting to a database. It reports
tables, columns, primary keys, foreign keys, nullable fields, and recognized
relationship targets. Dynamic and unresolved targets remain labeled in the
output. `scan` also bundles the map in the browser explorer, where entities can
be searched and followed to their source definitions.

The bundled examples include a runnable SQLAlchemy project and Django app, and
the example guide documents the supported declaration patterns:

```sh
atlas database-map examples/database_map/sqlalchemy --format json --out .atlas/sqlalchemy-map.json
atlas database-map examples/database_map/sqlalchemy --format mermaid --out .atlas/sqlalchemy-map.mmd
atlas database-map examples/database_map/django_project --format html --out .atlas/django-map.html
atlas scan examples/database_map/sqlalchemy --out .atlas/sqlalchemy
atlas serve .atlas/sqlalchemy
```

See [the database map example guide](examples/database_map/README.md) for the
SQLAlchemy and Django declarations Atlas recognizes and commands to run them.

## Trace symbol impact

`impact` indexes a project and traces a selected Python or Rust symbol through callers, importers, and subclasses. Reports include route references, related tests, affected files, and clickable source locations. Use the symbol-first form with `--root` to run it before editing:

```sh
uv run atlas impact CheckoutService --root examples/impact_report/sample_app --depth 2
uv run atlas impact CheckoutService --root examples/impact_report/sample_app --scope production --format json
uv run atlas impact CheckoutService --root examples/impact_report/sample_app --format html --output /tmp/impact.html
```

`--depth` controls how many dependency hops to follow. `--scope production` or `--scope tests` filters relationship records by source file, while the default `all` includes both. Related tests remain listed for context. The report supports terminal, JSON, and standalone HTML output. The existing project-first form (`atlas impact PROJECT --symbol SYMBOL`) remains available for scripts that already use it.

Run the fixture walkthrough from the repository root:

```sh
uv run atlas scan examples/impact_report/sample_app --out /tmp/impact-index
uv run atlas impact CheckoutService --root examples/impact_report/sample_app --depth 2
uv run atlas impact CheckoutService --root examples/impact_report/sample_app --format html --output /tmp/impact.html
```

Open `/tmp/impact.html` to navigate from the checkout service to its endpoint, inherited implementation, pricing dependency, and test. The fixture also includes a Rust function for symbol lookup.

The included mini shop remains available for exploring module and symbol relationships:

```sh
uv run codebase-atlas scan examples/mini_shop --out .atlas
uv run codebase-atlas serve .atlas
```

The explorer stays local to the machine running it. The generated index contains source excerpts for navigation, so keep the output directory private when the repository is private.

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
