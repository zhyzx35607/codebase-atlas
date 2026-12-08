"""真实运行扫描命令和示例服务，核对 OpenAPI、标签及源码行。"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

REPOSITORY = Path(__file__).resolve().parents[1]
EXAMPLE = REPOSITORY / "examples" / "route_map"
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}


def _read_json(url: str) -> dict:
    with urlopen(url, timeout=2) as response:
        return json.load(response)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-route-map-") as temporary:
        output = Path(temporary) / "route-map.html"
        executable = Path(sys.executable).with_name("atlas")
        command = (
            [str(executable)]
            if executable.exists()
            else [sys.executable, "-m", "atlas"]
        )
        scanned = subprocess.run(
            command
            + ["routes", str(EXAMPLE), "--format", "json", "--html", str(output)],
            cwd=REPOSITORY,
            check=True,
            capture_output=True,
            text=True,
        )
        report = json.loads(scanned.stdout)
        assert output.is_file(), "扫描没有生成 HTML"
        static = {
            (method, route["path"]): route
            for route in report["routes"]
            # 全目录也包含独立的 route_demo 应用，此处对照实际启动的书架服务。
            if route["resolved"] and not route["source_path"].startswith("route_demo/")
            for method in route["methods"]
        }
        assert len(static) == 6, "应有六组静态方法与路径"
        assert any(
            "diagnostic_path" in item["expression"] for item in report["pending"]
        ), "动态路径必须列为待确认"
        for route in report["routes"]:
            source = (EXAMPLE / route["source_path"]).read_text(encoding="utf-8")
            assert (
                f"def {route['handler_name']}("
                in source.splitlines()[route["lineno"] - 1]
            )

        with socket.socket() as available:
            available.bind(("localhost", 0))
            port = available.getsockname()[1]
        base_url = f"http://localhost:{port}"
        with tempfile.TemporaryFile(mode="w+") as log:
            service = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "examples.route_map.main:app",
                    "--host",
                    "localhost",
                    "--port",
                    str(port),
                ],
                cwd=REPOSITORY,
                stdout=log,
                stderr=log,
            )
            try:
                deadline = time.monotonic() + 20
                while True:
                    try:
                        schema = _read_json(f"{base_url}/openapi.json")
                        break
                    except (URLError, TimeoutError):
                        if service.poll() is not None or time.monotonic() >= deadline:
                            log.seek(0)
                            raise RuntimeError(
                                f"示例服务未就绪：{log.read()}"
                            ) from None
                        time.sleep(0.1)
                actual = {
                    (method.upper(), path): operation
                    for path, item in schema["paths"].items()
                    for method, operation in item.items()
                    if method in HTTP_METHODS
                }
                assert set(static) <= set(actual), "扫描结果与真实 OpenAPI 不符"
                assert set(actual) - set(static) == {("GET", "/diagnostics")}
                for key, route in static.items():
                    assert set(route["tags"]) == set(actual[key].get("tags", [])), key
                assert _read_json(f"{base_url}/health")["status"] == "ok"
                assert _read_json(f"{base_url}/api/v1/catalog/products/1")["id"] == 1
            finally:
                service.terminate()
                try:
                    service.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    service.kill()
                    service.wait(timeout=5)
    print(
        "接口地图冒烟通过：六组静态方法与路径、继承标签、源码行及一项动态路径均与真实服务核对完成。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
