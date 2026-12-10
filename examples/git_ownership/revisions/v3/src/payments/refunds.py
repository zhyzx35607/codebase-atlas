"""退款状态处理。"""


def request_refund(order: dict[str, int | str]) -> dict[str, int | str]:
    """为已付款订单创建退款请求。"""
    if order.get("status") != "已付款":
        raise ValueError("只有已付款订单可以退款")
    return {**order, "status": "退款处理中"}
