from fastapi import APIRouter

router = APIRouter(prefix="/orders", tags=["订单"])


@router.get("/{order_id}", tags=["详情"])
def read_order(order_id: int):
    return {"id": order_id, "items": ["tea"]}


@router.api_route("", methods=["POST", "PUT"], tags=["写入"])
def save_order():
    return {"id": 42, "saved": True}
