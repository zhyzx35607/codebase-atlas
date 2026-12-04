from pricing import discounted_total

PRICES = {"book": 12.0, "lamp": 28.0}


def price_for(sku, quantity=1):
    if quantity < 1:
        return 0.0
    return discounted_total(PRICES[sku], quantity)
