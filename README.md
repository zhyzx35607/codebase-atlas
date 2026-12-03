# Codebase Atlas

Codebase Atlas builds a clickable map of a Python repository on your machine. It indexes modules, classes, functions, imports, and statically resolvable references, then serves a local browser explorer for search, source navigation, dependencies, and likely change impact.

The scan uses Python's AST and writes a self-contained index to the output directory. Repository code is not uploaded.

## Quickstart

Install uv and Python 3.10 or newer. From this repository, install the project and scan a Python project:

```sh
uv sync
uv run codebase-atlas scan ./project --out .atlas
uv run codebase-atlas serve .atlas
```

Open the local address printed by `serve`. Search for a symbol, select it to view its source, and use the dependency and impact views to follow related code. Impact includes direct module importers and resolved callers. Unresolved and heuristic references are identified separately from established static references.

Try the included project with:

```sh
uv run codebase-atlas scan examples/mini_shop --out .atlas
uv run codebase-atlas serve .atlas
```

The explorer stays local to the machine running it. The generated index contains source excerpts for navigation, so keep the output directory private when the repository is private.

## Development

```sh
uv sync --dev
uv run pytest
uv build
```
