from __future__ import annotations

from pathlib import Path

from codebase_atlas.api_catalog import build_api_catalog

REPOSITORY = Path(__file__).resolve().parents[1]


def test_catalog_extracts_fastapi_path_query_and_model_body_fields() -> None:
    catalog = build_api_catalog(
        REPOSITORY / "examples/api_catalog", "http://localhost:8000"
    )

    assert len(catalog["routes"]) == 3
    listing = next(
        route
        for route in catalog["routes"]
        if route["path"] == "/api/books" and "GET" in route["methods"]
    )
    assert listing["prefixes"] == ["/api"]
    assert [field["name"] for field in listing["query_fields"]] == [
        "q",
        "limit",
    ]
    path_route = next(
        route for route in catalog["routes"] if "{book_id}" in (route["path"] or "")
    )
    assert [field["name"] for field in path_route["path_fields"]] == ["book_id"]
    assert listing["body_fields"] == []
    create = next(route for route in catalog["routes"] if "POST" in route["methods"])
    assert create["body_example"] == {
        "title": "请填写",
        "author": "请填写",
        "price": 1.0,
    }
    assert "--data" in create["curl"]


def test_catalog_marks_dynamic_router_prefix_and_path_as_pending(
    tmp_path: Path,
) -> None:
    (tmp_path / "app.py").write_text(
        "from fastapi import APIRouter, FastAPI\n"
        "PREFIX = '/api'\n"
        "suffix = build_suffix()\n"
        "app = FastAPI()\n"
        "router = APIRouter(prefix=PREFIX)\n"
        "@router.get('/items/{item_id}' + suffix)\n"
        "def item(item_id: int, value):\n"
        "    return value\n"
        "app.include_router(router)\n",
        encoding="utf-8",
    )

    route = build_api_catalog(tmp_path, "http://localhost:8000")["routes"][0]

    assert route["resolved"] is False
    assert route["uncertain"] is True
    assert "待补充" in route["path_display"]
    assert route["prefixes"] == ["/api"]
    assert [field["name"] for field in route["path_fields"]] == ["item_id"]
    assert route["query_fields"][0]["name"] == "value"
    assert route["query_fields"][0]["known"] is False


def test_catalog_resolves_imported_models_and_marks_complex_types_pending(
    tmp_path: Path,
) -> None:
    (tmp_path / "schemas.py").write_text(
        "from pydantic import BaseModel, Field\n"
        "class CreateItem(BaseModel):\n"
        "    title: str = Field(alias='display-title')\n",
        encoding="utf-8",
    )
    (tmp_path / "app.py").write_text(
        "from fastapi import APIRouter, FastAPI, Query\n"
        "from .schemas import CreateItem\n"
        "app = FastAPI()\n"
        "router = APIRouter(prefix='/v1')\n"
        "@router.post('/items')\n"
        "def create(item: CreateItem, tags: list[str] | None = Query(None, alias='tag')):\n"
        "    return item\n"
        "app.include_router(router)\n",
        encoding="utf-8",
    )

    route = build_api_catalog(tmp_path, "http://localhost:8000")["routes"][0]

    assert route["body_example"] == {"display-title": "请填写"}
    assert route["query_fields"][0]["name"] == "tag"
    assert route["query_fields"][0]["known"] is False
    assert route["uncertain"] is True
