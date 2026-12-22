from .catalog import get_item
from .pricing import calculate_total


def create_order(item_id: str, quantity: int) -> dict[str, int | str]:
    item = get_item(item_id)
    return {
        "item_id": item_id,
        "total": calculate_total(int(item["price"]), quantity),
    }
