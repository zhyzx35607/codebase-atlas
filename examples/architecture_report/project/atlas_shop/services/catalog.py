"""商品目录服务。"""

import httpx


def featured_products(client: httpx.Client | None = None) -> list[dict[str, str]]:
    """读取本地示例商品，实际同步场景可通过 httpx 访问上游目录。"""
    if client is not None:
        response = client.get("https://catalog.example.test/products")
        response.raise_for_status()
        return response.json()

    return [
        {"sku": "atlas-mug", "name": "Atlas 咖啡杯"},
        {"sku": "atlas-notebook", "name": "Atlas 笔记本"},
    ]
