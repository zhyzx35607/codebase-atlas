from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if arguments and arguments[0] == "serve":
        from .server import main as serve_main

        return serve_main(arguments[1:])

    from .cli import main as cli_main

    return cli_main(arguments)
