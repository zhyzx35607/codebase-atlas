"""Exercise symbol indexing and exact source locations through the CLI."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SYMBOL_NAME = "recover_current_pytest_root_cause"
SOURCE_PATH = Path("src/recovery.py")
SOURCE = f'def {SYMBOL_NAME}():\n    return "verified"\n'


def run_cli(
    command: list[str], project: Path, environment: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=project,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )
    print(f"$ {shlex.join(command)}")
    print(f"exit code: {result.returncode}")
    for label, output in (("stdout", result.stdout), ("stderr", result.stderr)):
        print(f"{label}:")
        if output:
            print(output, end="" if output.endswith("\n") else "\n")
        else:
            print("(empty)")
    if result.returncode:
        raise subprocess.CalledProcessError(
            result.returncode, command, output=result.stdout, stderr=result.stderr
        )
    return result


def main() -> int:
    temporary_root = os.environ.get("TMPDIR")
    with tempfile.TemporaryDirectory(
        prefix="atlas-current-pytest-", dir=temporary_root
    ) as temporary_directory:
        project = Path(temporary_directory)
        source_file = project / SOURCE_PATH
        source_file.parent.mkdir(parents=True)
        source_file.write_text(SOURCE, encoding="utf-8")
        atlas_directory = project / ".atlas"

        environment = os.environ.copy()
        import_paths = (ROOT / "src", ROOT, environment.get("PYTHONPATH", ""))
        environment["PYTHONPATH"] = os.pathsep.join(
            str(path) for path in import_paths if path
        )
        command = [sys.executable, "-m", "codebase_atlas"]

        run_cli(
            [
                *command,
                "scan",
                str(project),
                "--out",
                str(atlas_directory),
            ],
            project,
            environment,
        )

        index = json.loads((atlas_directory / "index.json").read_text(encoding="utf-8"))
        matches = [
            symbol
            for symbol in index["symbols"]
            if symbol["name"] == SYMBOL_NAME
            and symbol["path"] == SOURCE_PATH.as_posix()
        ]
        if len(matches) != 1 or matches[0]["lineno"] != 1:
            raise AssertionError(f"Unexpected indexed symbol location: {matches}")

        search = run_cli(
            [
                *command,
                "search",
                "recover_current_pytest",
                "--atlas",
                str(atlas_directory),
                "--kind",
                "function",
            ],
            project,
            environment,
        )
        location = f"{SOURCE_PATH.as_posix()}:1"
        if SYMBOL_NAME not in search.stdout or location not in search.stdout:
            raise AssertionError(
                f"CLI search did not report {SYMBOL_NAME} at {location}:\n"
                f"{search.stdout}"
            )

    print(f"CLI smoke passed: {SYMBOL_NAME} resolves to {location}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
