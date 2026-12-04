# HTTP route examples

These small apps show the registration patterns indexed by Atlas: FastAPI
`@router.get(...)` decorators mounted through `include_router`, and Flask
`@blueprint.get(...)` decorators mounted with a literal `url_prefix`.

Install the optional runtime packages into the workspace's temporary venv and
start either app from the repository root:

```sh
python3 -m venv "${TMPDIR:-/tmp}/venv"
uv pip install --python "${TMPDIR:-/tmp}/venv/bin/python" fastapi uvicorn flask
PYTHONPATH=examples/http_routes "${TMPDIR:-/tmp}/venv/bin/uvicorn" fastapi_app.app:app --host 127.0.0.1 --port 8101
```

FastAPI serves `GET /api/items/{item_id}` and `GET /api/health`. For Flask,
stop FastAPI and run:

```sh
PYTHONPATH=examples/http_routes "${TMPDIR:-/tmp}/venv/bin/flask" --app flask_app.app run --host 127.0.0.1 --port 8102
```

Flask serves `GET /api/items/<int:item_id>` and `GET /api/health`. Exercise
both apps, inspect their indexed route records, and open the combined browser
explorer with:

```sh
uv pip install --python "${TMPDIR:-/tmp}/venv/bin/python" -e . fastapi uvicorn flask
ATLAS_EXECUTABLE="${TMPDIR:-/tmp}/venv/bin/atlas" "${TMPDIR:-/tmp}/venv/bin/python" scripts/smoke-http-routes.py
```

The smoke script runs both servers, requests `/api/items/42`, checks route
prefixes and indexed handler locations through `atlas routes`, builds an index
with the installed `atlas` command, and opens the combined Routes explorer.
Press Ctrl+C to stop its local servers. Add `--check-only` to verify everything
and exit without opening a browser; pass `--python` when your framework
dependencies are installed outside `${TMPDIR:-/tmp}/venv`.
