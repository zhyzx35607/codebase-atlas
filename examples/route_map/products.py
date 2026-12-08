"""商品接口：空路径、多个请求方法和路径参数。"""

from fastapi import APIRouter

router = APIRouter(prefix="/products", tags=["商品"])


@router.get("")
async def list_products() -> list[dict[str, str | int]]:
    return [{"id": 1, "title": "后端接手指南"}]


@router.api_route("/search", methods=["GET", "POST"], tags=["检索"])
async def search_products(q: str = "") -> dict[str, str]:
    return {"query": q}


@router.get("/{product_id}", tags=["详情"])
async def get_product(product_id: int) -> dict[str, str | int]:
    return {"id": product_id, "title": "后端接手指南"}
