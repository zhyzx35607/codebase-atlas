from .pricing import total


def checkout(unit_price: int, quantity: int) -> int:
    return total(unit_price, quantity)
