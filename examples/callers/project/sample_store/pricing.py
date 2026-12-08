"""订单定价逻辑。"""


def calculate_discount(subtotal: int, rate: int) -> int:
    """根据折扣率计算订单优惠金额。"""
    return subtotal * rate // 100
