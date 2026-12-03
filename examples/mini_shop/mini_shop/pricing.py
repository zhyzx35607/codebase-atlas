"""Price calculations for checkout."""


def line_total(unit_price: float, quantity: int) -> float:
    """Calculate the total for one product line."""
    return unit_price * quantity
