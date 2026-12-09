_STOCK = {"tea": 12, "cup": 0}


def is_available(product_id: str) -> bool:
    return _STOCK.get(product_id, 0) > 0
