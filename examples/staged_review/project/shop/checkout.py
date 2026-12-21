from shop.pricing import calculate_discount


def checkout_total(amount: int) -> int:
    return amount - calculate_discount(amount)
