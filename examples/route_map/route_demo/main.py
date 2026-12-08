from fastapi import FastAPI

from .routers.api import router as api_router
from .routers.preview import router as preview_router

app = FastAPI(title="接口地图示例")


@app.get("/health", tags=["状态"])
async def health():
    return {"status": "ok"}


app.include_router(api_router, prefix="/v1", tags=["公开接口"])
app.include_router(preview_router, prefix="/internal", tags=["内部接口"])
