def discounted_total(unit_price, quantity):
    subtotal = unit_price * quantity
    if quantity >= 5:
        return round(subtotal * 0.85, 2)
    if quantity >= 3:
        return round(subtotal * 0.9, 2)
    return subtotal
