"""A factory that imports the checkout service."""

from .checkout import CheckoutService


def create_checkout() -> CheckoutService:
    return CheckoutService()
