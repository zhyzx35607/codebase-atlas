from flask import Blueprint, Flask

app = Flask(__name__)
api = Blueprint("api", __name__, url_prefix="/api")


@api.get("/items/<int:item_id>")
def get_item(item_id: int) -> dict[str, int | str]:
    return {"id": item_id, "name": f"item-{item_id}"}


@api.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.register_blueprint(api)
