from __future__ import annotations

import json
from pathlib import Path

from codebase_atlas.api_catalog import (
    build_api_catalog,
    render_html,
    render_terminal,
)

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


def test_query_model_and_scalar_body_examples_are_executable(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text(
        "from typing import Annotated\n"
        "from fastapi import Body, FastAPI, Query\n"
        "from pydantic import BaseModel\n"
        "class Filters(BaseModel):\n"
        "    limit: int = 10\n"
        "app = FastAPI()\n"
        "@app.get('/items')\n"
        "def list_items(filters: Annotated[Filters, Query()]):\n"
        "    return []\n"
        "@app.post('/count')\n"
        "def set_count(count: Annotated[int, Body()]):\n"
        "    return count\n"
        "@app.post('/embedded-count')\n"
        "def set_embedded_count(count: Annotated[int, Body(embed=True)]):\n"
        "    return count\n",
        encoding="utf-8",
    )

    catalog = build_api_catalog(project, "http://localhost:8000")
    listing = next(route for route in catalog["routes"] if route["path"] == "/items")
    update = next(route for route in catalog["routes"] if route["path"] == "/count")
    embedded = next(
        route for route in catalog["routes"] if route["path"] == "/embedded-count"
    )
    assert [field["name"] for field in listing["query_fields"]] == ["limit"]
    assert listing["body_fields"] == []
    assert update["body_example"] == 1
    assert "--data 1" in update["curl"]
    assert embedded["body_example"] == {"count": 1}


def test_html_source_link_resolves_when_report_is_outside_project(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text(
        "from fastapi import FastAPI\n"
        "app = FastAPI()\n"
        "@app.get('/items')\n"
        "def list_items():\n"
        "    return []\n",
        encoding="utf-8",
    )
    report = tmp_path / "reports" / "catalog.html"
    catalog = build_api_catalog(project, "http://localhost:8000")

    rendered = render_html(catalog, report)

    assert "href='../project/app.py#L4'" in rendered


def test_sensitive_defaults_are_redacted_from_catalog_outputs(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "from fastapi import FastAPI, Query\n"
        "from pydantic import BaseModel, Field\n"
        "app = FastAPI()\n"
        "class Credentials(BaseModel):\n"
        "    password: str = Field('body-should-not-show', alias='display-name')\n"
        "@app.get('/login')\n"
        "def login(accessToken: str = Query('query-should-not-show')):\n"
        "    return accessToken\n"
        "@app.post('/credentials')\n"
        "def create(payload: Credentials):\n"
        "    return payload\n",
        encoding="utf-8",
    )

    base_url = (
        "http://"
        + "base-user:base-should-not-show"
        + "@localhost:8000?access_token=url-should-not-show&version=2"
    )
    catalog = build_api_catalog(tmp_path, base_url)
    login = next(route for route in catalog["routes"] if route["path"] == "/login")
    create = next(
        route for route in catalog["routes"] if route["path"] == "/credentials"
    )
    assert login["query_fields"][0]["example"] == "请填写"
    assert login["query_fields"][0]["known"] is False
    assert create["body_fields"][0]["example"] == "请填写"
    rendered = (
        json.dumps(catalog, ensure_ascii=False)
        + render_terminal(catalog)
        + render_html(catalog, tmp_path / "api-catalog.html")
    )
    assert "body-should-not-show" not in rendered
    assert "query-should-not-show" not in rendered
    assert "base-user" not in rendered
    assert "base-should-not-show" not in rendered
    assert "url-should-not-show" not in rendered
    assert "REDACTED:REDACTED@localhost:8000" in rendered
