"""当前商品与定价公开接口。"""


def lookup_product(
    product_id: str, *, locale: str = "zh-CN"
) -> dict[str, str | int] | None:
    """按商品编号查找商品；语言参数为后续本地化预留。"""
    products = {
        "tea": {"name": "山茶乌龙", "price_cents": 2800},
        "coffee": {"name": "日晒咖啡", "price_cents": 3600},
    }
    if locale not in {"zh-CN", "en-US"}:
        raise ValueError(f"不支持的语言：{locale}")
    return products.get(product_id)


def estimate_tax(subtotal_cents: int, tax_rate: float) -> int:
    """按税率估算税额。"""
    return round(subtotal_cents * tax_rate)


class DiscountPolicy:
    """按固定金额计算折扣的策略基类。"""
    ...


class PriceQuote(DiscountPolicy):
    """单件商品报价。"""

    def __init__(
        self, unit_price_cents: int, quantity: int = 1, discount_cents: int = 0
    ) -> None:
        self.unit_price_cents = unit_price_cents
        self.quantity = quantity
        self.discount_cents = discount_cents

    def total(self, discount_cents: int = 0) -> int:
        """返回扣除折扣后的报价总额。"""
        discount = min(
            self.unit_price_cents * self.quantity,
            self.discount_cents + discount_cents,
        )
        return max(0, self.unit_price_cents * self.quantity - discount)


class ShippingQuote:
    """配送费用报价。"""

    def __init__(self, distance_km: int) -> None:
        self.distance_km = distance_km

    def total(self) -> int:
        """返回配送费用，单位为分。"""
        return 500 + self.distance_km * 20
