"""Orchestrate the two domain dependencies for an order."""

from .inventory import reserve_stock
from .pricing import calculate_total


class CheckoutService:
    def checkout(
        self, sku: str, quantity: int, unit_price: int
    ) -> dict[str, int | str]:
        if not reserve_stock(sku, quantity):
            raise ValueError("stock is unavailable")
        return {"sku": sku, "total": calculate_total(unit_price, quantity)}
