#!/usr/bin/env python3
"""Run the HTTP route examples and open their Atlas explorer."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "http_routes"
APPS = (
    ("fastapi_app", "fastapi", "/api/items/{item_id}", ["/api", "/items"]),
    ("flask_app", "flask", "/api/items/<int:item_id>", ["/api"]),
)


def free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def run(command: list[str], env: dict[str, str]) -> str:
    return subprocess.run(
        command, cwd=ROOT, env=env, check=True, capture_output=True, text=True
    ).stdout


def wait_for_server(process: subprocess.Popen[bytes], url: str) -> None:
    for _ in range(50):
        if process.poll() is not None:
            raise RuntimeError(f"Server exited before it became ready: {url}")
        try:
            with urllib.request.urlopen(url, timeout=1):
                return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError(f"Timed out waiting for {url}")


def request_item(url: str) -> None:
    with urllib.request.urlopen(url, timeout=5) as response:
        result = json.loads(response.read())
    if result != {"id": 42, "name": "item-42"}:
        raise RuntimeError(f"Unexpected response from {url}: {result}")
    print(f"GET {url} -> {result}")


def check_routes(
    atlas: str,
    app_name: str,
    framework: str,
    path: str,
    prefixes: list[str],
    env: dict[str, str],
) -> None:
    project = EXAMPLES / app_name
    print(run([atlas, "routes", str(project)], env).rstrip())
    routes = json.loads(run([atlas, "routes", str(project), "--json"], env))
    route = next(
        (
            item
            for item in routes
            if item["framework"] == framework
            and item["methods"] == ["GET"]
            and item["path"] == path
            and item["handler_name"] == "get_item"
        ),
        None,
    )
    if route is None or route["prefixes"] != prefixes:
        raise RuntimeError(f"Missing expected {framework} route {path}: {route}")
    source = project / route["source_path"]
    line = source.read_text(encoding="utf-8").splitlines()[route["lineno"] - 1]
    if not line.lstrip().startswith(("def get_item", "async def get_item")):
        raise RuntimeError(
            f"Handler source location is wrong: {source}:{route['lineno']}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--atlas", default=os.environ.get("ATLAS_EXECUTABLE", "atlas"))
    parser.add_argument("--python", default=os.environ.get("HTTP_ROUTES_PYTHON"))
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="verify the explorer without opening a browser",
    )
    args = parser.parse_args()
    atlas = shutil.which(args.atlas)
    if atlas is None:
        parser.error(f"Could not find installed atlas executable: {args.atlas}")
    runtime_python = args.python or str(Path(atlas).resolve().with_name("python"))
    if not Path(runtime_python).is_file():
        runtime_python = sys.executable
    installed = subprocess.run(
        [runtime_python, "-c", "import fastapi, uvicorn, flask"],
        check=False,
        capture_output=True,
    )
    if installed.returncode:
        parser.error(
            "Install fastapi, uvicorn, and flask in the Atlas Python environment."
        )

    with tempfile.TemporaryDirectory(
        prefix=".http-routes-smoke-", dir=ROOT
    ) as temporary:
        env = os.environ.copy()
        env["TMPDIR"] = temporary
        env["PYTHONPATH"] = os.pathsep.join(
            [str(EXAMPLES), env.get("PYTHONPATH", "")]
        ).rstrip(os.pathsep)
        processes: list[subprocess.Popen[bytes]] = []
        try:
            servers = []
            for app_name, framework, path, prefixes in APPS:
                port = free_port()
                if framework == "fastapi":
                    command = [runtime_python, "-m", "uvicorn", "fastapi_app.app:app"]
                else:
                    command = [
                        runtime_python,
                        "-m",
                        "flask",
                        "--app",
                        "flask_app.app",
                        "run",
                        "--no-reload",
                    ]
                command += ["--host", "127.0.0.1", "--port", str(port)]
                process = subprocess.Popen(
                    command,
                    cwd=ROOT,
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                processes.append(process)
                servers.append((app_name, framework, path, prefixes, port, process))

            for app_name, framework, path, prefixes, port, process in servers:
                base = f"http://127.0.0.1:{port}"
                wait_for_server(process, f"{base}/api/health")
                request_item(f"{base}/api/items/42")
                check_routes(atlas, app_name, framework, path, prefixes, env)

            index_dir = Path(temporary) / "atlas-index"
            run([atlas, "scan", str(EXAMPLES), "--out", str(index_dir)], env)
            index = json.loads((index_dir / "index.json").read_text(encoding="utf-8"))
            symbols = {symbol["id"]: symbol for symbol in index["symbols"]}
            for route in index["routes"]:
                handler = symbols.get(route["handler"])
                if handler is None or (handler["path"], handler["lineno"]) != (
                    route["source_path"],
                    route["lineno"],
                ):
                    raise RuntimeError(
                        f"Handler link does not match its source: {route}"
                    )

            port = free_port()
            explorer = subprocess.Popen(
                [
                    atlas,
                    "serve",
                    str(index_dir),
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                cwd=ROOT,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            processes.append(explorer)
            url = f"http://127.0.0.1:{port}/"
            wait_for_server(explorer, url)
            with urllib.request.urlopen(url, timeout=5) as response:
                page = response.read().decode("utf-8")
            if 'data-view="routes"' not in page or 'id="route-list"' not in page:
                raise RuntimeError("The served page does not include the Routes view")
            with urllib.request.urlopen(url + "app.js", timeout=5):
                pass
            print(f"Explorer ready: {url}")
            if args.check_only:
                return 0
            if not webbrowser.open(url, new=2):
                print("Open the explorer URL in your browser.")
            print("Press Ctrl+C to stop the example apps and explorer.")
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            return 0
        finally:
            for process in processes:
                if process.poll() is None:
                    process.terminate()
            for process in processes:
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
