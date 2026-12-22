_AVAILABLE_QUANTITIES = {"item-a": 8, "item-b": 0}


def is_in_stock(item_id: str) -> bool:
    return _AVAILABLE_QUANTITIES.get(item_id, 0) > 0
