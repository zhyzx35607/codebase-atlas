import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from atlas.endpoint_explorer import main


class EndpointCliTest(unittest.TestCase):
    def test_list_and_show_filter_methods_and_keep_call_certainty(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            project = Path(temporary_directory) / "shop"
            package = project / "shop"
            package.mkdir(parents=True)
            (package / "__init__.py").write_text("", encoding="utf-8")
            (package / "helpers.py").write_text(
                "def lookup_order():\n    return {'id': 1}\n",
                encoding="utf-8",
            )
            (package / "app.py").write_text(
                "from fastapi import APIRouter, FastAPI\n"
                "from .helpers import lookup_order\n"
                "app = FastAPI()\n"
                "router = APIRouter()\n"
                "@router.get('/orders')\n"
                "def get_orders():\n    lookup_order()\n    unindexed_call()\n"
                "@router.post('/orders')\n"
                "def create_order():\n    return {'created': True}\n"
                "app.include_router(router, prefix='/api')\n",
                encoding="utf-8",
            )

            list_output = io.StringIO()
            with contextlib.redirect_stdout(list_output):
                self.assertEqual(main(["list", str(project), "--format", "json"]), 0)
            routes = json.loads(list_output.getvalue())
            self.assertEqual(
                {(route["methods"][0], route["path"]) for route in routes},
                {("GET", "/api/orders"), ("POST", "/api/orders")},
            )

            show_output = io.StringIO()
            with contextlib.redirect_stdout(show_output):
                self.assertEqual(
                    main(
                        [
                            "show",
                            str(project),
                            "--method",
                            "GET",
                            "--path",
                            "/api/orders",
                            "--format",
                            "json",
                        ]
                    ),
                    0,
                )
            endpoint = json.loads(show_output.getvalue())

        self.assertEqual(endpoint["route"]["handler_name"], "get_orders")
        self.assertEqual(endpoint["route"]["prefixes"], ["/api"])
        self.assertEqual(endpoint["handler"]["path"], "shop/app.py")
        self.assertEqual(endpoint["handler"]["lineno"], 6)
        callees = {callee["name"]: callee for callee in endpoint["callees"]}
        self.assertEqual(callees["lookup_order"]["status"], "static")
        self.assertEqual(callees["lookup_order"]["symbol"]["path"], "shop/helpers.py")
        self.assertEqual(callees["unindexed_call"]["status"], "unresolved")
        self.assertIsNone(callees["unindexed_call"]["symbol"])


if __name__ == "__main__":
    unittest.main()
