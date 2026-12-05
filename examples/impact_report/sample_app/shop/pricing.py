"""Pricing functions used by checkout."""


def calculate_total(unit_price: int, quantity: int) -> int:
    return apply_discount(unit_price * quantity)


def apply_discount(subtotal: int) -> int:
    return subtotal
