import tempfile
import unittest
from pathlib import Path

from atlas.route_map import scan_routes


class RouteMapExtractionTest(unittest.TestCase):
    def test_resolves_nested_imported_routers_and_reports_dynamic_routes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "api.py").write_text(
                "from fastapi import APIRouter, FastAPI\n"
                "from routers.catalog import router as catalog_router\n"
                "app = FastAPI()\n"
                "outer = APIRouter(prefix='/api', tags=['api'])\n"
                "outer.include_router(catalog_router, prefix='/v1', tags=['v1'])\n"
                "app.include_router(outer)\n"
                "@app.get('/health')\n"
                "def health(): return {'ok': True}\n",
                encoding="utf-8",
            )
            (root / "routers").mkdir()
            (root / "routers/__init__.py").write_text("", encoding="utf-8")
            (root / "routers/catalog.py").write_text(
                "from fastapi import APIRouter\n"
                "router = APIRouter(prefix='/catalog', tags=['catalog'])\n"
                "@router.get('/items', tags=['public'])\n"
                "def list_items(): return []\n"
                "@router.get(make_path())\n"
                "def dynamic_item(): return None\n",
                encoding="utf-8",
            )

            result = scan_routes(root)

        paths = {
            route["path"]: route for route in result["routes"] if route["resolved"]
        }
        self.assertEqual(set(paths), {"/health", "/api/v1/catalog/items"})
        route = paths["/api/v1/catalog/items"]
        self.assertEqual(route["methods"], ["GET"])
        self.assertEqual(route["tags"], ["api", "v1", "catalog", "public"])
        self.assertEqual(route["handler_name"], "list_items")
        self.assertEqual(route["source_path"], "routers/catalog.py")
        self.assertEqual(route["lineno"], 4)
        self.assertEqual(result["sources"]["api.py"].splitlines()[2], "app = FastAPI()")
        dynamic = next(
            route
            for route in result["routes"]
            if route["handler_name"] == "dynamic_item"
        )
        self.assertIsNone(dynamic["path"])
        self.assertFalse(dynamic["resolved"])
        issue = next(
            item for item in result["pending"] if item["handler_name"] == "dynamic_item"
        )
        self.assertEqual(issue["kind"], "动态路径")
        self.assertEqual(issue["expression"], "make_path()")
        self.assertEqual(issue["source_path"], "routers/catalog.py")
        self.assertEqual(issue["lineno"], 6)

    def test_reports_each_literal_mount_and_unmounted_router(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "main.py").write_text(
                "from fastapi import APIRouter, FastAPI\n"
                "app = FastAPI()\n"
                "router = APIRouter()\n"
                "@router.post('/submit')\n"
                "def submit(): return {}\n"
                "app.include_router(router, prefix='/one')\n"
                "app.include_router(router, prefix='/two')\n"
                "unused = APIRouter(prefix='/unused')\n"
                "@unused.get('/x')\n"
                "def x(): return {}\n",
                encoding="utf-8",
            )

            result = scan_routes(root)

        self.assertEqual(
            {route["path"] for route in result["routes"] if route["resolved"]},
            {"/one/submit", "/two/submit"},
        )
        unmounted = next(
            route for route in result["routes"] if route["handler_name"] == "x"
        )
        self.assertIsNone(unmounted["path"])
        self.assertFalse(unmounted["resolved"])
        issue = next(
            item for item in result["pending"] if item.get("handler_name") == "x"
        )
        self.assertEqual(issue["kind"], "未确认挂载")
        self.assertEqual(issue["source_path"], "main.py")


if __name__ == "__main__":
    unittest.main()
