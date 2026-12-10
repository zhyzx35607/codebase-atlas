"""结账流程。"""

from catalog.pricing import price_for


def create_order(product_id: str, quantity: int) -> dict[str, int | str]:
    """构建待付款订单。"""
    return {
        "product_id": product_id,
        "quantity": quantity,
        "total_cents": price_for(product_id, quantity),
        "status": "待付款",
    }


def confirm_payment(order: dict[str, int | str]) -> dict[str, int | str]:
    """将订单标记为已付款。"""
    return {**order, "status": "已付款"}
