"""版本路由把商品和管理接口分组挂载。"""

from fastapi import APIRouter

from . import admin
from .products import router as products_router

router = APIRouter(prefix="/v1", tags=["版本一"])
router.include_router(products_router, prefix="/catalog", tags=["商品目录"])
router.include_router(admin.router, prefix="/management", tags=["管理"])
