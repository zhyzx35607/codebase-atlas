import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from codebase_atlas.cli import main
from codebase_atlas.indexer import index_project, scan


class RouteIndexTest(unittest.TestCase):
    def test_ignores_calls_on_imported_non_route_objects(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            project = Path(temporary_directory) / "sample"
            project.mkdir()
            (project / "helpers.py").write_text(
                "class Helper:\n    def run(self):\n        return None\n",
                encoding="utf-8",
            )
            (project / "app.py").write_text(
                "from helpers import Helper\nHelper.run()\n",
                encoding="utf-8",
            )

            self.assertEqual(index_project(project)["routes"], [])

    def test_indexes_prefixes_methods_handlers_and_dynamic_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            project = Path(temporary_directory) / "sample"
            package = project / "sample"
            package.mkdir(parents=True)
            (package / "__init__.py").write_text("", encoding="utf-8")
            (package / "helpers.py").write_text(
                "def load_item():\n    return {'id': 1}\n",
                encoding="utf-8",
            )
            (package / "router_defs.py").write_text(
                "from fastapi import APIRouter\n"
                "from .helpers import load_item\n"
                "router = APIRouter(prefix='/external')\n"
                "@router.get('/items')\n"
                "def imported_router_items():\n    return load_item()\n",
                encoding="utf-8",
            )
            (package / "api.py").write_text(
                "import fastapi\n"
                "from flask import Blueprint, Flask\n"
                "from .helpers import load_item\n"
                "from .router_defs import router as imported_router\n"
                "app = fastapi.FastAPI()\n"
                "router = fastapi.APIRouter(prefix='/api')\n"
                "@router.api_route('/items', methods=['GET', 'POST'])\n"
                "def list_items():\n    return load_item()\n"
                "@router.get(make_path())\n"
                "def dynamic_item():\n    return None\n"
                "app.include_router(router, prefix='/v1')\n"
                "app.include_router(imported_router, prefix='/mounted')\n"
                "flask_app = Flask(__name__)\n"
                "blueprint = Blueprint('catalog', __name__, url_prefix='/store')\n"
                "@blueprint.route('/items', methods=['GET', 'DELETE'])\n"
                "def flask_items():\n    return 'ok'\n"
                "flask_app.register_blueprint(blueprint)\n",
                encoding="utf-8",
            )

            index = index_project(project)
            output = Path(temporary_directory) / "atlas"
            scan(project, output)
            serialized = json.loads((output / "index.json").read_text(encoding="utf-8"))

        fastapi_route = next(
            route for route in index["routes"] if route["handler_name"] == "list_items"
        )
        self.assertEqual(fastapi_route["framework"], "fastapi")
        self.assertEqual(fastapi_route["methods"], ["GET", "POST"])
        self.assertEqual(fastapi_route["path"], "/v1/api/items")
        self.assertEqual(fastapi_route["prefixes"], ["/v1", "/api"])
        self.assertIn(
            fastapi_route["handler"], {symbol["id"] for symbol in index["symbols"]}
        )

        imported_router = next(
            route
            for route in index["routes"]
            if route["handler_name"] == "imported_router_items"
        )
        self.assertEqual(imported_router["path"], "/mounted/external/items")
        self.assertEqual(imported_router["module"], "sample.router_defs")

        flask_route = next(
            route for route in index["routes"] if route["handler_name"] == "flask_items"
        )
        self.assertEqual(flask_route["framework"], "flask")
        self.assertEqual(flask_route["methods"], ["DELETE", "GET"])
        self.assertEqual(flask_route["path"], "/store/items")
        self.assertEqual(flask_route["prefixes"], ["/store"])

        dynamic_route = next(
            route
            for route in index["routes"]
            if route["handler_name"] == "dynamic_item"
        )
        self.assertFalse(dynamic_route["resolved"])
        self.assertIsNone(dynamic_route["path"])
        self.assertEqual(
            dynamic_route["path_expression"], "'/v1' + '/api' + make_path()"
        )

        call = next(
            reference
            for reference in serialized["references"]
            if reference["target"] == "load_item"
        )
        self.assertTrue(call["resolved"])
        self.assertEqual(call["from"], fastapi_route["handler"])

    def test_routes_command_prints_readable_and_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            project = Path(temporary_directory) / "sample"
            project.mkdir()
            (project / "app.py").write_text(
                "from flask import Blueprint, Flask\napp = Flask(__name__)\n"
                "health_routes = Blueprint('health', __name__, url_prefix='/v1')\n"
                "@health_routes.get('/health')\ndef health():\n    return 'ok'\n"
                "@health_routes.get(make_health_path())\ndef dynamic_health():\n    return 'ok'\n"
                "app.register_blueprint(health_routes)\n",
                encoding="utf-8",
            )
            terminal_output = io.StringIO()
            with contextlib.redirect_stdout(terminal_output):
                self.assertEqual(main(["routes", str(project)]), 0)
            self.assertIn("GET", terminal_output.getvalue())
            self.assertIn("/v1/health", terminal_output.getvalue())
            self.assertIn("分组：app", terminal_output.getvalue())
            self.assertIn("app.py:", terminal_output.getvalue())
            self.assertIn(
                "待确认（'/v1' + make_health_path()）", terminal_output.getvalue()
            )

            json_output = io.StringIO()
            with contextlib.redirect_stdout(json_output):
                self.assertEqual(main(["routes", str(project), "--json"]), 0)
            json_routes = json.loads(json_output.getvalue())
            self.assertEqual(json_routes[0]["path"], "/v1/health")
            self.assertFalse(json_routes[1]["resolved"])

            markdown_output = io.StringIO()
            with contextlib.redirect_stdout(markdown_output):
                self.assertEqual(
                    main(["routes", str(project), "--format", "markdown"]), 0
                )
            self.assertIn(
                "| 方法 | 完整路径 | 处理函数 | 源码位置 | 分组 | 标签 |",
                markdown_output.getvalue(),
            )
            self.assertIn(
                "| GET | /v1/health | health | app.py:5 | app | — |",
                markdown_output.getvalue(),
            )

    def test_routes_command_includes_indexed_flask_routes_in_fastapi_projects(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            project = Path(temporary_directory) / "sample"
            project.mkdir()
            (project / "app.py").write_text(
                "from fastapi import FastAPI\n"
                "from flask import Flask\n"
                "api = FastAPI()\n"
                "@api.get('/fast')\n"
                "def fast_handler(): return 'fast'\n"
                "flask_app = Flask(__name__)\n"
                "@flask_app.get('/flask')\n"
                "def flask_handler(): return 'flask'\n",
                encoding="utf-8",
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main(["routes", str(project), "--format", "json"]), 0)

        routes = json.loads(output.getvalue())["routes"]
        self.assertEqual(
            {
                (route["framework"], route["path"], route["handler_name"])
                for route in routes
            },
            {
                ("fastapi", "/fast", "fast_handler"),
                ("flask", "/flask", "flask_handler"),
            },
        )


if __name__ == "__main__":
    unittest.main()
