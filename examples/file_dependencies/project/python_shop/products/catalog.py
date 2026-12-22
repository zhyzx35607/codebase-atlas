from python_shop.shared.currency import format_currency


class Product:
    def __init__(self, label: str, price: int) -> None:
        self.label = label
        self.price = price

    def display_price(self) -> str:
        return format_currency(self.price)
