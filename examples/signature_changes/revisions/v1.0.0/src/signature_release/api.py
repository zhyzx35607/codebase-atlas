"""首个发布版本的公开订单接口。"""

__all__ = ["Order", "body_only", "get_order"]


def get_order(order_id: int) -> dict[str, int]:
    """按编号读取订单。"""
    return {"order_id": order_id}


def body_only(value: int) -> int:
    """此函数会在后续版本中只修改函数体。"""
    return value + 1


class Order:
    """订单对象。"""

    def total(self, subtotal_cents: int) -> int:
        """返回订单总价。"""
        return subtotal_cents
