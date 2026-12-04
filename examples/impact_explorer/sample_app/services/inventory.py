"""A small inventory boundary for the checkout example."""


def reserve_stock(sku: str, quantity: int) -> bool:
    """Return whether the requested stock can be reserved."""
    return bool(sku) and quantity > 0
