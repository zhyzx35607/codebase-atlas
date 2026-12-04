from fastapi import APIRouter, FastAPI

from .orders import fetch_orders


app = FastAPI(title="Atlas endpoint explorer example")
api = APIRouter(prefix="/api")


@api.get("/orders")
def list_orders():
    return fetch_orders()


app.include_router(api)
