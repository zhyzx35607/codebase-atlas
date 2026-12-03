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
uv build
```
