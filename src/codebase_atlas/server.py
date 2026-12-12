from __future__ import annotations

import argparse
import json
import sys
from functools import lru_cache, partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


@lru_cache(maxsize=16)
def _project_root(directory: Path) -> Path | None:
    try:
        source_root = (
            (directory / "source_root.txt")
            .read_bytes()
            .removesuffix(b"\n")
            .decode("utf-8")
        )
    except (OSError, UnicodeError):
        source_root = ""

    if not source_root:
        try:
            index = json.loads((directory / "index.json").read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return None
        source_root = index.get("source_root")

    if not isinstance(source_root, str) or not source_root:
        return None
    return (directory / source_root).resolve()


class _ChineseArgumentParser(argparse.ArgumentParser):
    def __init__(self, *args: object, **kwargs: object) -> None:
        kwargs["add_help"] = False
        super().__init__(*args, **kwargs)
        self._positionals.title = "位置参数"
        self._optionals.title = "选项"
        self.add_argument("-h", "--help", action="help", help="显示此帮助信息并退出")

    def format_help(self) -> str:
        return (
            super()
            .format_help()
            .replace("usage: ", "用法：", 1)
            .replace("位置参数:", "位置参数：")
            .replace("选项:", "选项：")
        )

    def format_usage(self) -> str:
        return super().format_usage().replace("usage: ", "用法：", 1)

    def error(self, message: str) -> None:
        missing_prefix = "the following arguments are required: "
        choice_marker = ": invalid choice: "
        choices_marker = " (choose from "
        if message.startswith(missing_prefix):
            message = f"缺少必填参数：{message[len(missing_prefix) :]}"
        elif message.startswith("argument ") and choice_marker in message:
            argument, details = message[len("argument ") :].split(choice_marker, 1)
            value, separator, choices = details.partition(choices_marker)
            if separator and choices.endswith(")"):
                message = f"参数 {argument} 的值无效：{value}。可选值：{choices[:-1]}"

        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: 错误：{message}\n")


class _AtlasRequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: object, directory: str, **kwargs: object) -> None:
        super().__init__(*args, directory=directory, **kwargs)

    def _json(self, result: dict[str, object]) -> None:
        payload = json.dumps(result, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        if parsed.path not in {"/api/history", "/api/commit"}:
            super().do_GET()
            return
        project_root = _project_root(Path(self.directory))
        if project_root is None:
            self._json(
                {
                    "available": False,
                    "reason": "This Atlas index is not connected to a source directory. Re-run `atlas scan`.",
                }
            )
            return

        query = parse_qs(parsed.query)
        from .history import GitHistory

        history = GitHistory(project_root)
        if parsed.path == "/api/commit":
            revision = query.get("hash", [""])[0]
            self._json(
                history.commit(revision)
                if revision
                else {"available": False, "reason": "A commit hash is required."}
            )
            return

        path = query.get("path", [""])[0]
        if not path:
            self._json(
                {
                    "available": False,
                    "reason": "A repository-relative file path is required.",
                    "commits": [],
                    "blame": [],
                }
            )
            return
        try:
            start_value = query.get("start", [None])[0]
            end_value = query.get("end", [None])[0]
            start = int(start_value) if start_value else None
            end = int(end_value) if end_value else None
            limit = int(query.get("limit", ["20"])[0])
        except ValueError:
            self._json(
                {
                    "available": False,
                    "reason": "Line numbers and limit must be integers.",
                    "commits": [],
                    "blame": [],
                }
            )
            return

        result = history.file_history(path, start=start, end=end, limit=limit)
        result["blame"] = []
        if result.get("available"):
            if start is None:
                source = project_root / path
                try:
                    line_count = len(source.read_bytes().splitlines())
                except OSError:
                    line_count = 0
                blame_start, blame_end = (1, min(line_count, 200))
            else:
                blame_start = max(1, start)
                blame_end = max(blame_start, end if end is not None else blame_start)
            if blame_end >= blame_start:
                blame = history.blame(
                    path, blame_start, min(blame_end, blame_start + 199)
                )
                result["blame"] = blame.get("blame", [])
                if not blame.get("available"):
                    result["blame_reason"] = blame.get("reason")
        self._json(result)


def serve(atlas: Path, host: str, port: int) -> None:
    directory = atlas.expanduser().resolve()
    if not directory.is_dir():
        raise ValueError(f"Atlas directory does not exist: {directory}")
    handler = partial(_AtlasRequestHandler, directory=str(directory))
    server = ThreadingHTTPServer((host, port), handler)
    print(f"Serving {directory} at http://{host}:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nAtlas server stopped.")
    finally:
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = _ChineseArgumentParser(
        prog="codebase-atlas serve",
        description="在浏览器中查看生成的 Atlas 索引。",
    )
    parser.add_argument("atlas", type=Path, help="由 scan 命令生成的目录")
    parser.add_argument(
        "--host", default="127.0.0.1", help="监听地址（默认：127.0.0.1）"
    )
    parser.add_argument("--port", type=int, default=8000, help="监听端口（默认：8000）")
    args = parser.parse_args(argv)
    try:
        serve(args.atlas, args.host, args.port)
    except (OSError, TypeError, ValueError) as error:
        parser.error(str(error))
    return 0
