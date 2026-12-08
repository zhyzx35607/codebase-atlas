"""购物车的定价与结账流程，供待办清单示例扫描。"""


def subtotal(items: list[dict[str, int]]) -> int:
    return sum(item["price_cents"] * item["quantity"] for item in items)


def apply_discount(amount_cents: int, coupon: str | None) -> int:
    if not coupon:
        return amount_cents

    # TODO: 从优惠券服务读取折扣规则，避免在调用方重复维护比例。
    return amount_cents * 90 // 100


def checkout(items: list[dict[str, int]], coupon: str | None = None) -> dict[str, int]:
    total = apply_discount(subtotal(items), coupon)
    # FIXME: 付款失败时目前没有恢复已预留库存。
    return {"total_cents": total, "item_count": len(items)}
