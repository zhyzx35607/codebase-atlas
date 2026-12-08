import os

from fastapi import APIRouter

router = APIRouter(prefix="/preview", tags=["预览"])


@router.get(os.getenv("ATLAS_PREVIEW_PATH", "/latest"), tags=["动态"])
def preview():
    return {"message": "此地址由运行环境决定，静态扫描应提示待确认。"}
