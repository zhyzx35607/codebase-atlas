from python_shop.products.catalog import Product


def checkout(product: Product) -> str:
    return product.label
