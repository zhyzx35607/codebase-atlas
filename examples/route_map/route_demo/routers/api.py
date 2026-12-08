from fastapi import APIRouter

from .orders import router as orders_router

router = APIRouter(prefix="/api", tags=["业务"])


@router.get("/catalog", tags=["目录"])
def list_catalog():
    return {"items": [{"id": "tea", "name": "红茶"}]}


router.include_router(orders_router, prefix="/shop", tags=["商店"])
