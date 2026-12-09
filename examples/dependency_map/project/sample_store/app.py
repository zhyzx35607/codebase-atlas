from .catalog import list_products
from .checkout import checkout


def main() -> None:
    products = list_products()
    print(checkout(products[0]["id"], 2))
