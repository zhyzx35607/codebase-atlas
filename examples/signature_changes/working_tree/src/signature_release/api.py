"""第二个发布版本之后尚未提交的订单接口修改。"""

__all__ = ["Order", "body_only", "get_order"]


def get_order(
    order_id: int,
    *,
    include_archived: bool = False,
    channel: str = "web",
) -> dict[str, int | str]:
    """按编号读取订单，可选返回归档标记和请求渠道。"""
    result: dict[str, int | str] = {"order_id": order_id, "channel": channel}
    if include_archived:
        result["archived"] = 1
    return result


def body_only(value: int) -> int:
    """此函数只变更了实现，没有变更签名。"""
    return value + 2


class Order:
    """订单对象。"""

    def total(self, subtotal_cents: int, discount_cents: int = 0) -> int:
        """返回扣除折扣后的订单总价。"""
        return max(0, subtotal_cents - discount_cents)
