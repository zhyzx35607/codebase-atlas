"""报表侧计算，故意包含一个同名函数。"""


def calculate_discount(subtotal: int, rate: int) -> int:
    """计算报表显示的估算折扣。"""
    return round(subtotal * rate / 100)


def report_discount(subtotal: int, rate: int) -> int:
    """生成报表中的折扣值。"""
    return calculate_discount(subtotal, rate)
