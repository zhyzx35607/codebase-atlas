"""应用入口。"""

from sample_store.orders import submit_order as submit


def checkout_route(subtotal: int, rate: int) -> int:
    """模拟一个接收结账请求的入口。"""
    return submit(subtotal, rate)
