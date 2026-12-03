from atlas_shop.domain.orders import place_order


def checkout(item_id: str, quantity: int) -> dict[str, object]:
    return place_order(item_id, quantity)
