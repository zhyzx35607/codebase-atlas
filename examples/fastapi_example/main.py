from fastapi import APIRouter, FastAPI

from .catalog import lookup_item


app = FastAPI(title="Atlas FastAPI example")
router = APIRouter(prefix="/api")


@router.get("/items/{item_id}")
async def get_item(item_id: int) -> dict[str, int | str]:
    return lookup_item(item_id)


app.include_router(router)
