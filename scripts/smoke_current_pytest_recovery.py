"""通过已安装的正式 CLI 检查符号索引与精确源码位置。"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

SYMBOL_NAME = "recover_current_pytest_root_cause"
SOURCE_PATH = Path("src/recovery.py")
SOURCE = f'def {SYMBOL_NAME}():\n    return "verified"\n'


def run_cli(command: list[str], project: Path) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=project,
        check=False,
        capture_output=True,
        text=True,
    )
    print(f"$ {shlex.join(command)}")
    print(f"退出码：{result.returncode}")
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
    executable = shutil.which("atlas")
    if executable is None:
        raise RuntimeError("未找到正式 atlas CLI，请先运行 uv sync --dev。")
    temporary_root = os.environ.get("TMPDIR")
    with tempfile.TemporaryDirectory(
        prefix="atlas-current-pytest-", dir=temporary_root
    ) as temporary_directory:
        project = Path(temporary_directory)
        source_file = project / SOURCE_PATH
        source_file.parent.mkdir(parents=True)
        source_file.write_text(SOURCE, encoding="utf-8")
        atlas_directory = project / ".atlas"
        run_cli(["git", "init", "-q", str(project)], project)
        print(f"示例源码：{SOURCE_PATH.as_posix()}")
        for line_number, source_line in enumerate(SOURCE.splitlines(), start=1):
            print(f"{line_number}: {source_line}")
        command = [executable]

        run_cli(
            [
                *command,
                "scan",
                str(project),
                "--out",
                str(atlas_directory),
            ],
            project,
        )

        index = json.loads((atlas_directory / "index.json").read_text(encoding="utf-8"))
        matches = [
            symbol
            for symbol in index["symbols"]
            if symbol["name"] == SYMBOL_NAME
            and symbol["path"] == SOURCE_PATH.as_posix()
        ]
        if len(matches) != 1 or matches[0]["lineno"] != 1:
            raise AssertionError(f"索引符号位置不准确：{matches}")
        print("索引符号：" + json.dumps(matches[0], ensure_ascii=False, sort_keys=True))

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
        )
        location = f"{SOURCE_PATH.as_posix()}:1"
        if SYMBOL_NAME not in search.stdout or location not in search.stdout:
            raise AssertionError(
                f"CLI 搜索没有将 {SYMBOL_NAME} 定位到 {location}：\n{search.stdout}"
            )

    print(f"CLI 冒烟检查通过：{SYMBOL_NAME} 准确定位到 {location}。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
