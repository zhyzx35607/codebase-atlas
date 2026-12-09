from .catalog import get_product
from .pricing import calculate_total


def checkout(product_id: str, quantity: int) -> dict[str, int | str]:
    product = get_product(product_id)
    return {
        "product": str(product["name"]),
        "total": calculate_total(int(product["price"]), quantity),
    }
