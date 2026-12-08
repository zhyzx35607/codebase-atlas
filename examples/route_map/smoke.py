"""运行真实 CLI 与示例服务，核对接口地图。"""

from __future__ import annotations

import html as html_escape
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    project = root / "examples" / "route_map" / "route_demo"
    scratch = root / ".tmp"
    scratch.mkdir(exist_ok=True)
    executable = Path(sys.executable).with_name("atlas")
    cli = [str(executable)] if executable.exists() else [sys.executable, "-m", "atlas"]
    with tempfile.TemporaryDirectory(prefix="route-map-", dir=scratch) as temporary:
        html = Path(temporary) / "routes.html"
        listing = subprocess.run(
            [*cli, "routes", str(project), "--html", str(html)],
            cwd=root,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=True,
        ).stdout
        result = subprocess.run(
            [*cli, "routes", str(project), "--format", "json"],
            cwd=root,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=True,
        )
        report = json.loads(result.stdout)
        routes = report["routes"]
        static = [route for route in routes if route["resolved"]]
        dynamic = [route for route in routes if not route["resolved"]]
        assert len(routes) == 5, routes
        assert len(static) == 4, static
        assert dynamic[0]["handler_name"] == "preview"
        assert dynamic[0]["path"] is None
        assert len(report["pending"]) == 1, report["pending"]
        assert report["pending"][0]["handler_name"] == "preview"
        assert report["pending"][0]["kind"] == "动态路径"
        assert "ATLAS_PREVIEW_PATH" in report["pending"][0]["expression"]
        assert "待确认" in listing
        rendered = html.read_text(encoding="utf-8")
        assert "read_order" in rendered
        for route in routes:
            lines = (
                (project / route["source_path"])
                .read_text(encoding="utf-8")
                .splitlines()
            )
            definition = lines[route["lineno"] - 1].strip()
            assert definition.startswith(
                (
                    f"def {route['handler_name']}(",
                    f"async def {route['handler_name']}(",
                )
            ), (route, definition)
            location = f"{route['source_path']}:{route['lineno']}"
            source_link = re.search(
                rf'href="#([^"]+)"[^>]*>{re.escape(html_escape.escape(location))}</a>',
                rendered,
            )
            assert source_link, location
            source_line = re.search(
                rf'<span class="code-line source-target" '
                rf'id="{re.escape(source_link.group(1))}">'
                rf'<span class="line-number" aria-hidden="true">\s*'
                rf"{route['lineno']}</span> "
                rf'<span class="line-text">'
                rf"{re.escape(html_escape.escape(definition))}</span></span>",
                rendered,
            )
            assert source_line, (route, location)

        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        base_url = f"http://127.0.0.1:{port}"
        dynamic_path = "/runtime-preview"
        environment = {**os.environ, "ATLAS_PREVIEW_PATH": dynamic_path}
        log_path = Path(temporary) / "uvicorn.log"
        with log_path.open("w", encoding="utf-8") as log:
            service = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "route_demo.main:app",
                    "--app-dir",
                    str(project.parent),
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                cwd=root,
                env=environment,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                for _ in range(300):
                    if service.poll() is not None:
                        raise AssertionError(
                            f"示例服务启动失败：\n{log_path.read_text(encoding='utf-8')}"
                        )
                    try:
                        with urlopen(f"{base_url}/openapi.json", timeout=1) as response:
                            schema = json.load(response)
                        break
                    except URLError:
                        time.sleep(0.1)
                else:
                    raise AssertionError(
                        "示例服务未在三十秒内就绪：\n"
                        f"{log_path.read_text(encoding='utf-8')}"
                    )

                runtime = {
                    (method.upper(), path): operation
                    for path, operations in schema["paths"].items()
                    for method, operation in operations.items()
                    if method
                    in {
                        "get",
                        "post",
                        "put",
                        "delete",
                        "patch",
                        "head",
                        "options",
                        "trace",
                    }
                }
                scanned = {
                    (method, route["path"])
                    for route in static
                    for method in route["methods"]
                }
                actual_dynamic_route = ("GET", f"/internal/preview{dynamic_path}")
                assert actual_dynamic_route in runtime
                assert actual_dynamic_route not in scanned
                assert scanned == set(runtime) - {actual_dynamic_route}
                for route in static:
                    for method in route["methods"]:
                        assert route["tags"] == runtime[(method, route["path"])]["tags"]
                assert dynamic[0]["tags"] == runtime[actual_dynamic_route]["tags"]
                with urlopen(
                    f"{base_url}/v1/api/shop/orders/42", timeout=2
                ) as response:
                    assert json.load(response)["id"] == 42
                with urlopen(
                    f"{base_url}/internal/preview{dynamic_path}", timeout=2
                ) as response:
                    assert response.status == 200
            finally:
                service.terminate()
                try:
                    service.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    service.kill()
                    service.wait(timeout=5)
        print(
            "核对通过：4 条静态路由、5 个方法与路径组合及标签均匹配真实 OpenAPI；1 条动态路由被列为待确认，没有猜测其运行地址。"
        )


if __name__ == "__main__":
    main()
