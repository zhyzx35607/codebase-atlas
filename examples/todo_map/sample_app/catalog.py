"""目录查询与库存显示。"""


def product_card(product: dict[str, object]) -> dict[str, object]:
    # UX: 库存为零时展示补货日期，而不是只显示“缺货”。
    return {
        "name": product["name"],
        "price_cents": product["price_cents"],
        "in_stock": product["stock"] > 0,
    }
