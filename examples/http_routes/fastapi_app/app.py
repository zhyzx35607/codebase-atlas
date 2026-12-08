from fastapi import APIRouter, FastAPI

app = FastAPI(title="Atlas FastAPI routes example")
api = APIRouter(prefix="/api")
items = APIRouter(prefix="/items")


@items.get("/{item_id}")
async def get_item(item_id: int) -> dict[str, int | str]:
    return {"id": item_id, "name": f"item-{item_id}"}


@api.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


api.include_router(items)
app.include_router(api)
