"""Stable sample catalog API before a release change."""


def get_item(item_id: str) -> dict[str, str | int] | None:
    return {"name": "sample item", "price_cents": 1250} if item_id == "item-1" else None


def legacy_total(prices: list[int]) -> int:
    return sum(prices)


class ItemQuote:
    def __init__(self, unit_price_cents: int, quantity: int = 1) -> None:
        self.unit_price_cents = unit_price_cents
        self.quantity = quantity

    def total(self) -> int:
        return self.unit_price_cents * self.quantity
