"""通过已安装的 atlas 入口核对跨文件调用及增量索引恢复。"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


def run_cli(arguments: list[str], project: Path, root: Path) -> str:
    command = [str(Path(sys.executable).with_name("atlas")), *arguments]
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    print("$ " + shlex.join(["atlas", *arguments]).replace(str(root), "<临时目录>"))
    result = subprocess.run(
        command,
        cwd=project,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    print(f"退出码：{result.returncode}")
    if result.returncode:
        raise RuntimeError(f"命令失败：\n{result.stdout}\n{result.stderr}")
    if arguments[0] != "symbol-query" and result.stdout:
        print(result.stdout.rstrip().replace(str(root), "<临时目录>"))
    if result.stderr:
        print("命令提示：" + result.stderr.rstrip().replace(str(root), "<临时目录>"))
    return result.stdout


def verify_query(payload: dict[str, Any], project: Path, phase: str) -> tuple[int, int]:
    if payload["schema"] != "codebase-atlas.symbol-query.v1":
        raise AssertionError("查询结构不正确")
    data = payload["data"]
    if data["exact"] is not True or data["with_calls"] is not True:
        raise AssertionError("未执行精确调用查询")
    if not (data["match_count"] == len(data["results"]) == 1):
        raise AssertionError("定义数量不正确")
    definition = data["results"][0]
    if definition["name"] != "find_product":
        raise AssertionError("返回了错误的符号")
    if definition["path"] != "catalog.py":
        raise AssertionError("定义路径不正确")
    definition_text = (project / definition["path"]).read_text(encoding="utf-8")
    definition_lines = definition_text.splitlines(keepends=True)
    definition_line = next(
        number
        for number, text in enumerate(definition_lines, start=1)
        if text.startswith("def find_product(")
    )
    if definition["line"] != definition_line:
        raise AssertionError("定义行与真实源码不一致")
    if definition["source"] != "".join(definition_lines[definition_line - 1 :]):
        raise AssertionError("定义文本与真实源码不一致")
    if len(definition["calls"]) != 1:
        raise AssertionError("跨文件调用数量不正确")
    call = definition["calls"][0]
    if call["path"] != "checkout.py":
        raise AssertionError("调用路径不正确")
    call_lines = (project / call["path"]).read_text(encoding="utf-8").splitlines()
    call_line = next(
        number
        for number, text in enumerate(call_lines, start=1)
        if text.strip().startswith("return lookup(")
    )
    if call["line"] != call_line:
        raise AssertionError("调用行与真实源码不一致")
    if call["source"] != call_lines[call_line - 1].strip().removeprefix("return "):
        raise AssertionError("调用文本与真实源码不一致")
    print(
        f"{phase}核对：定义 catalog.py:{definition_line}；"
        f"调用 checkout.py:{call_line} → {call['source']}"
    )
    return definition_line, call_line


def main() -> int:
    temporary_path = os.environ.get("TMPDIR") or tempfile.gettempdir()
    try:
        with tempfile.TemporaryDirectory(
            prefix="atlas-ruff-recovery-", dir=temporary_path
        ) as temporary_path:
            root = Path(temporary_path)
            project = root / "project"
            project.mkdir()
            definition_file = project / "catalog.py"
            definition_file.write_text(
                "def find_product(product_id):\n    return product_id\n",
                encoding="utf-8",
            )
            call_file = project / "checkout.py"
            call_file.write_text(
                "from catalog import find_product as lookup\n\n"
                "def checkout(product_id):\n    return lookup(product_id)\n",
                encoding="utf-8",
            )
            atlas = root / "atlas"
            run_cli(["scan", str(project), "--out", str(atlas)], project, root)
            query = [
                "symbol-query",
                "find_product",
                "--atlas",
                str(atlas),
                "--kind",
                "function",
                "--exact",
                "--calls",
                "--format",
                "json",
            ]
            original = verify_query(
                json.loads(run_cli(query, project, root)), project, "初次"
            )
            definition_file.write_text(
                "\n\n" + definition_file.read_text(encoding="utf-8"), encoding="utf-8"
            )
            call_file.write_text(
                "\n\n\n" + call_file.read_text(encoding="utf-8"), encoding="utf-8"
            )
            run_cli(
                ["incremental-index", str(project), "--atlas", str(atlas)],
                project,
                root,
            )
            recovered = verify_query(
                json.loads(run_cli(query, project, root)), project, "恢复后"
            )
            if not (recovered[0] > original[0] and recovered[1] > original[1]):
                raise AssertionError("定义与调用必须分别移动到真实的新行号")
    except (
        AssertionError,
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
        json.JSONDecodeError,
        KeyError,
        StopIteration,
        TypeError,
    ) as error:
        print(
            f"恢复冒烟失败：{error}".replace(temporary_path, "<临时目录>"),
            file=sys.stderr,
        )
        return 1
    print("恢复冒烟通过：已安装 atlas 入口完成跨文件精确查询及增量位置恢复。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
