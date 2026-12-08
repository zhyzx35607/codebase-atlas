def calculate_net_price(price, tax_rate, discount_rate):
    discounted = price * (1 - discount_rate)
    tax = discounted * tax_rate
    return round(discounted + tax, 2)


def calculate_gross_price(base, margin, fee_rate):
    marked_up = base * (1 + margin)
    fee = marked_up * fee_rate
    return round(marked_up - fee, 3)
