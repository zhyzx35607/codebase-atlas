"""另一组独立路由。"""

from fastapi import APIRouter

router = APIRouter(prefix="/status", tags=["运维"])


@router.get("")
async def service_status() -> dict[str, str]:
    return {"service": "ready"}
