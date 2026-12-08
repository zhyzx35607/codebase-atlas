"""报表侧的金额格式化逻辑，故意与计费模块有同名函数。"""


def calculate_total(amount: float) -> int:
    """报表展示使用的同名转换函数。"""
    return int(amount + 0.5)
