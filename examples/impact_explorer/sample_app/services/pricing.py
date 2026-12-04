"""Price calculation used by checkout."""


def calculate_total(unit_price: int, quantity: int) -> int:
    """Calculate a checkout total in cents."""
    return unit_price * quantity
