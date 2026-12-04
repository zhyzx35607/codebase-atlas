ITEMS = {
    "book": {"name": "Field Guide", "price": 18},
    "mug": {"name": "Atlas Mug", "price": 12},
}


def find_item(item_id: str) -> dict[str, object]:
    return ITEMS[item_id]
