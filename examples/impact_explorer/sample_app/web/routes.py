"""HTTP endpoint that delegates to the checkout service."""

from fastapi import FastAPI

from ..services.checkout import CheckoutService

app = FastAPI()


@app.post("/checkout")
def checkout_endpoint(sku: str, quantity: int, unit_price: int) -> dict[str, int | str]:
    return CheckoutService().checkout(sku, quantity, unit_price)
