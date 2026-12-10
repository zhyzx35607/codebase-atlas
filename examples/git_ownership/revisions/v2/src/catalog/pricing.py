"""商品价格计算。"""

from .products import find_product


def price_for(product_id: str, quantity: int) -> int:
    """返回商品总价，单位为分。"""
    if quantity < 1:
        raise ValueError("购买数量必须大于零")
    product = find_product(product_id)
    if product is None:
        raise KeyError(product_id)
    return int(product["price_cents"]) * quantity
