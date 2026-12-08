"""服务入口：挂载嵌套路由，并保留一个需要人工确认的动态路径。"""

from fastapi import FastAPI

from . import api

app = FastAPI(title="书架接口地图示例")


@app.get("/health", tags=["健康"])
async def health() -> dict[str, str]:
    return {"status": "ok"}


def diagnostic_path() -> str:
    return "/diagnostics"


@app.get(diagnostic_path(), tags=["待确认示例"])
async def diagnostics() -> dict[str, str]:
    return {"说明": "运行时路径存在，静态扫描应显示待确认"}


app.include_router(api.router, prefix="/api", tags=["公共接口"])
