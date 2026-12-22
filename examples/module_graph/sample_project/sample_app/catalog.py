from .inventory import is_in_stock

_ITEMS = (
    {"id": "item-a", "price": 12},
    {"id": "item-b", "price": 20},
)


def available_items() -> list[dict[str, int | str]]:
    return [item for item in _ITEMS if is_in_stock(str(item["id"]))]


def get_item(item_id: str) -> dict[str, int | str]:
    return next(item for item in _ITEMS if item["id"] == item_id)
