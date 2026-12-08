"""A test that exercises the checkout service."""

from shop.checkout import CheckoutService


def test_checkout_total() -> None:
    assert CheckoutService().checkout(125, 2) == {"total": 250}
