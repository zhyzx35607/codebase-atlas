#!/bin/sh
set -eu

fixture_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repo_dir=${1:-"$fixture_dir/repository"}
repo_dir=$(mkdir -p "$repo_dir" && CDPATH= cd -- "$repo_dir" && pwd)

if [ -e "$repo_dir/.git" ]; then
    printf 'Git repository already exists at %s\n' "$repo_dir" >&2
    printf 'Remove that fixture directory before creating its history again.\n' >&2
    exit 1
fi

mkdir -p "$repo_dir/src"
git -C "$repo_dir" init --quiet -b main
git -C "$repo_dir" config user.name "Atlas Fixture"
git -C "$repo_dir" config user.email "atlas-fixture"

cp "$fixture_dir/revisions/v1/catalog.py" "$repo_dir/src/catalog.py"
git -C "$repo_dir" add src/catalog.py
git -C "$repo_dir" commit --quiet -m "Add catalog price lookup"

cp "$fixture_dir/revisions/v2/catalog.py" "$repo_dir/src/catalog.py"
cp "$fixture_dir/revisions/v2/pricing.py" "$repo_dir/src/pricing.py"
git -C "$repo_dir" add src/catalog.py src/pricing.py
git -C "$repo_dir" commit --quiet -m "Apply multi-item discounts to catalog pricing"

cp "$fixture_dir/revisions/v3/catalog.py" "$repo_dir/src/catalog.py"
cp "$fixture_dir/revisions/v3/pricing.py" "$repo_dir/src/pricing.py"
git -C "$repo_dir" add src/catalog.py src/pricing.py
git -C "$repo_dir" commit --quiet -m "Validate quantities and refine discounts"

printf 'Created fixture repository at %s\n' "$repo_dir"
