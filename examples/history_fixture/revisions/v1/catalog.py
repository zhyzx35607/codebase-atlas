PRICES = {"book": 12.0, "lamp": 28.0}


def price_for(sku, quantity=1):
    return PRICES[sku] * quantity
