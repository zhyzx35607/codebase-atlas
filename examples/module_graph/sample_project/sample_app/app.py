from .catalog import available_items
from .checkout import create_order


def main() -> dict[str, int | str]:
    item = available_items()[0]
    return create_order(str(item["id"]), 2)
