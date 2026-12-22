"""Stable sample catalog API after a release change."""


def get_item(item_id: str, *, locale: str = "en") -> dict[str, str | int] | None:
    item = {"name": "sample item", "price_cents": 1250} if item_id == "item-1" else None
    if item is not None:
        item["name"] = f"{item['name']} ({locale})"
    return item


def estimate_tax(subtotal_cents: int, rate: float) -> int:
    return round(subtotal_cents * rate)


class ItemQuote:
    def __init__(
        self, unit_price_cents: int, quantity: int = 1, discount_cents: int = 0
    ) -> None:
        self.unit_price_cents = unit_price_cents
        self.quantity = quantity
        self.discount_cents = discount_cents

    def total(self, *, discount_cents: int = 0) -> int:
        gross = self.unit_price_cents * self.quantity
        return max(0, gross - self.discount_cents - discount_cents)
