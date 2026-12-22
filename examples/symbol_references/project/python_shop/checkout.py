from python_shop.pricing import total_price


def checkout(items: list[int]) -> int:
    return total_price(items)
