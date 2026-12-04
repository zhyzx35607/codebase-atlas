from atlas_shop.storage.catalog import find_item


def place_order(item_id: str, quantity: int) -> dict[str, object]:
    item = find_item(item_id)
    return {"item": item, "quantity": quantity, "total": item["price"] * quantity}
