from flask import Blueprint, Flask, jsonify

from .catalog import lookup_item


items = Blueprint("items", __name__)


@items.get("/items/<int:item_id>")
def get_item(item_id: int):
    return jsonify(lookup_item(item_id))


app = Flask(__name__)
app.register_blueprint(items, url_prefix="/api")
