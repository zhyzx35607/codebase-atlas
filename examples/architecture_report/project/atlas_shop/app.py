"""FastAPI 应用定义。"""

from fastapi import FastAPI

from atlas_shop.routes import router

app = FastAPI(title="Atlas Shop")
app.include_router(router, prefix="/api")
