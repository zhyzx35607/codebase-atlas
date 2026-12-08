"""订单计费逻辑。"""


def normalize_amount(amount: int) -> int:
    """将金额规范为非负整数。"""
    return max(0, amount)


def calculate_total(amount: int) -> int:
    """计算订单总额。"""
    return normalize_amount(amount)


def factorial(value: int) -> int:
    """递归计算阶乘，用于验证调用展开会终止。"""
    if value <= 1:
        return 1
    return value * factorial(value - 1)
