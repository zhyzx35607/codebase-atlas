from pricing import discounted_total

PRICES = {"book": 12.0, "lamp": 28.0}


def price_for(sku, quantity=1):
    if quantity < 1:
        raise ValueError("购买数量必须大于零")
    return discounted_total(PRICES[sku], quantity)


class Catalog:
    def quote(self, sku, quantity=1):
        if quantity < 1:
            raise ValueError("购买数量必须大于零")
        return discounted_total(PRICES[sku], quantity)
