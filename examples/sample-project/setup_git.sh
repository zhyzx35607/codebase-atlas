#!/bin/sh
set -eu

project_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$project_dir"
git init --quiet --initial-branch=main .
git config user.name Fixture
git config user.email fixture@localhost

mkdir -p sample_shop tests
cat > sample_shop/__init__.py <<'PY'
"""Sample shop used by the Atlas review example."""
PY
cat > sample_shop/api.py <<'PY'
def checkout(item_id, quantity):
    return {"item_id": item_id, "total": quantity * 12}


def place_order(item_id, quantity):
    return checkout(item_id, quantity)["total"]


def quote_order(item_id):
    return checkout(item_id, 1)["total"]
PY
cat > tests/test_checkout.py <<'PY'
from sample_shop.api import place_order, quote_order


def test_order_and_quote_totals():
    assert place_order("book", 2) == 24
    assert quote_order("book") == 12
PY
git add sample_shop tests
git -c user.name=Fixture -c user.email=fixture@localhost commit --quiet -m "Add sample checkout"

git switch --quiet --create feature
cat > sample_shop/api.py <<'PY'
def apply_coupon(total):
    return max(total - 5, 0)


def checkout(item_id, quantity):
    return {"item_id": item_id, "total": apply_coupon(quantity * 12)}


def place_order(item_id, quantity):
    return checkout(item_id, quantity)["total"]


def quote_order(item_id):
    return checkout(item_id, 1)["total"]
PY
git add sample_shop/api.py
git -c user.name=Fixture -c user.email=fixture@localhost commit --quiet -m "Apply a sample checkout coupon"
