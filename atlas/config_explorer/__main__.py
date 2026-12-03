from __future__ import annotations

import argparse
from pathlib import Path

from .scanner import scan


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m atlas.config_explorer")
    commands = parser.add_subparsers(dest="command", required=True)
    scan_command = commands.add_parser(
        "scan", help="find configuration definitions and references"
    )
    scan_command.add_argument("path", type=Path, help="project directory to scan")
    scan_command.add_argument(
        "--html", type=Path, required=True, help="write a self-contained explorer page"
    )
    args = parser.parse_args(argv)

    try:
        results = scan(args.path, args.html)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    setting_count = len(results["configurations"])
    reference_count = sum(len(item["uses"]) for item in results["configurations"])
    print(
        f"Found {setting_count} settings and {reference_count} code references. Wrote {args.html.expanduser()}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
