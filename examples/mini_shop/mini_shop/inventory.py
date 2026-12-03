"""A tiny in-memory inventory."""

STOCK = {"atlas-book": 4, "sold-out": 0}


def lookup_stock(sku: str) -> int:
    """Return the available quantity for a SKU."""
    return STOCK.get(sku, 0)
