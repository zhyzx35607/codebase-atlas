"""商品目录的 HTTP 路由。"""

from fastapi import APIRouter

from atlas_shop.services.catalog import featured_products

router = APIRouter()


@router.get("/products")
def list_products() -> list[dict[str, str]]:
    return featured_products()
