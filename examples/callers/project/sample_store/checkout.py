"""结账流程。"""

from sample_store.pricing import calculate_discount as discount_for_order


def build_invoice(subtotal: int, rate: int) -> int:
    """计算订单应付金额。"""
    discount = discount_for_order(subtotal, rate)
    return subtotal - discount
