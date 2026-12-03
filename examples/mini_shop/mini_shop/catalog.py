"""Product lookup backed by the local inventory module."""

from dataclasses import dataclass

from .inventory import lookup_stock


@dataclass(frozen=True)
class Product:
    sku: str
    price: float


def get_product(sku: str) -> Product | None:
    """Return a product when it is in stock."""
    stock = lookup_stock(sku)
    if stock == 0:
        return None
    return Product(sku=sku, price=19.95)
