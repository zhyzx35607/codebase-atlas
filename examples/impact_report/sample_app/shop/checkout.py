"""Checkout service and a specialized subclass."""

from .pricing import calculate_total


class CheckoutService:
    def checkout(self, unit_price: int, quantity: int) -> dict[str, int]:
        return {"total": calculate_total(unit_price, quantity)}


class ExpressCheckoutService(CheckoutService):
    """Checkout variant that inherits the standard checkout behavior."""
