"""门店库存补货规则。"""


def restock_quantity(current_stock: int, target_stock: int) -> int:
    if target_stock < 0:
        raise ValueError("目标库存不能为负数。")

    # TODO: 将补货目标改为从各仓库的库存策略读取。
    return max(0, target_stock - current_stock)
