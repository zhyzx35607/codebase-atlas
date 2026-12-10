"""商品目录数据。"""

PRODUCTS = {
    "tea": {"name": "山茶乌龙", "price_cents": 2800},
    "coffee": {"name": "日晒咖啡", "price_cents": 3600},
}


def find_product(product_id: str) -> dict[str, str | int] | None:
    """按编号查找商品。"""
    return PRODUCTS.get(product_id)
