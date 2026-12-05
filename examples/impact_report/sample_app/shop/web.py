"""HTTP endpoint that delegates to checkout."""

from fastapi import FastAPI

from .checkout import CheckoutService

app = FastAPI()


@app.post("/checkout")
def checkout_endpoint(unit_price: int, quantity: int) -> dict[str, int]:
    return CheckoutService().checkout(unit_price, quantity)
