from .inventory import is_available

_PRODUCTS = (
    {"id": "tea", "name": "乌龙茶", "price": 28},
    {"id": "cup", "name": "茶杯", "price": 45},
)


def list_products() -> list[dict[str, str | int]]:
    return [product for product in _PRODUCTS if is_available(product["id"])]


def get_product(product_id: str) -> dict[str, str | int]:
    return next(product for product in _PRODUCTS if product["id"] == product_id)
