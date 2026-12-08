"""订单服务。"""

from sample_store.checkout import build_invoice as make_invoice


def submit_order(subtotal: int, rate: int) -> int:
    """提交订单并返回发票金额。"""
    return make_invoice(subtotal, rate)
