from shop.pricing import calculate_discount


def build_invoice(amount):
    discount = calculate_discount(amount)
    return amount - discount
