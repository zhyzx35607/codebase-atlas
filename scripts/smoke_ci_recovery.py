"""Exercise the CLI against a temporary source tree for CI recovery checks."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
SOURCE_PATH = Path("src/recovery.py")
SYMBOL_NAME = "recover_ci_failure"
SOURCE = (
    '"""Temporary CI recovery fixture."""\n'
    "\n"
    "\n"
    f"def {SYMBOL_NAME}():\n"
    '    return "verified"\n'
)
DEFINITION_LINE = 4


def _cli_command() -> list[str]:
    """Run the CLI installed by uv sync in the repository environment."""
    uv = shutil.which("uv")
    if uv is None:
        raise RuntimeError("未找到 uv；请先运行 uv sync --dev。")
    return [uv, "run", "--project", str(REPOSITORY), "--no-sync", "atlas"]


def _environment() -> dict[str, str]:
    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return environment


def _run_cli(*arguments: str) -> subprocess.CompletedProcess[str]:
    command = _cli_command() + list(arguments)
    rendered = shlex.join(command)
    print(f"$ {rendered}", flush=True)
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        env=_environment(),
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    print(f"stdout:\n{result.stdout}", flush=True)
    print(f"stderr:\n{result.stderr}", flush=True)
    print(f"exit code: {result.returncode}", flush=True)
    if result.returncode:
        raise RuntimeError(f"命令失败（{result.returncode}）：{rendered}")
    return result


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
    with tempfile.TemporaryDirectory(
        prefix="atlas-ci-recovery-", dir=temporary_root
    ) as temporary_directory:
        project = Path(temporary_directory)
        source_file = project / SOURCE_PATH
        source_file.parent.mkdir(parents=True)
        source_file.write_text(SOURCE, encoding="utf-8")
        atlas_directory = project / ".atlas"

        _run_cli("scan", str(project), "--out", str(atlas_directory))
        index_path = atlas_directory / "index.json"
        if not index_path.is_file():
            raise AssertionError("scan 没有生成 .atlas/index.json")

        index = json.loads(index_path.read_text(encoding="utf-8"))
        matches = [
            symbol
            for symbol in index["symbols"]
            if symbol["name"] == SYMBOL_NAME
            and symbol["path"] == SOURCE_PATH.as_posix()
        ]
        if len(matches) != 1 or matches[0]["lineno"] != DEFINITION_LINE:
            raise AssertionError(f"索引符号位置不准确：{matches}")

        search = _run_cli(
            "search",
            SYMBOL_NAME,
            "--atlas",
            str(atlas_directory),
            "--kind",
            "function",
        )
        location = f"{SOURCE_PATH.as_posix()}:{DEFINITION_LINE}"
        if SYMBOL_NAME not in search.stdout or location not in search.stdout:
            raise AssertionError(
                f"CLI 搜索没有将 {SYMBOL_NAME} 定位到 {location}：\n{search.stdout}"
            )

    print(f"CI 恢复冒烟检查通过：{SYMBOL_NAME} 准确定位到 {location}。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
