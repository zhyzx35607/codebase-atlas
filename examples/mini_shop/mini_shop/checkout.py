"""Checkout entry point for the demonstration project."""

from .catalog import get_product
from .pricing import line_total


def checkout(sku: str, quantity: int = 1) -> float | None:
    """Return the order line total, or None when the item is unavailable."""
    product = get_product(sku)
    if product is None:
        return None
    return line_total(product.price, quantity)
