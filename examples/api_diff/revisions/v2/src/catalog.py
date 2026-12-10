"""增加税额估算后的商品与定价公开接口。"""


def lookup_product(product_id: str) -> dict[str, str | int] | None:
    """按商品编号查找商品。"""
    products = {
        "tea": {"name": "山茶乌龙", "price_cents": 2800},
        "coffee": {"name": "日晒咖啡", "price_cents": 3600},
    }
    return products.get(product_id)


def legacy_total(prices: list[int]) -> int:
    """计算旧版购物车总价。"""
    return sum(prices)


def estimate_tax(subtotal_cents: int, tax_rate: float) -> int:
    """按税率估算税额。"""
    return round(subtotal_cents * tax_rate)


class LegacyCart:
    """旧版购物车。"""

    def add_price(self, price_cents: int) -> None:
        """加入一个商品价格。"""
        self.prices.append(price_cents)

    def __init__(self) -> None:
        self.prices: list[int] = []


class PriceQuote:
    """单件商品报价。"""

    def __init__(self, unit_price_cents: int, quantity: int = 1) -> None:
        self.unit_price_cents = unit_price_cents
        self.quantity = quantity

    def total(self) -> int:
        """返回报价总额。"""
        return self.unit_price_cents * self.quantity
