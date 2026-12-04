"""A compact test consumer of the checkout service."""

from ..services.checkout import CheckoutService


def test_checkout_totals() -> None:
    result = CheckoutService().checkout("SKU-1", 2, 125)
    assert result == {"sku": "SKU-1", "total": 250}
