"""Exercise the project-wide module guide against an isolated Python fixture."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _write(project: Path, relative_path: str, content: str) -> None:
    target = project / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def main() -> int:
    with tempfile.TemporaryDirectory(
        prefix="atlas-module-guide-", dir=os.environ.get("TMPDIR")
    ) as temporary:
        root = Path(temporary)
        project = root / "sample-project"
        _write(
            project,
            "sample_app/__init__.py",
            '"""Sample application for managing inventory orders."""\n',
        )
        _write(
            project,
            "sample_app/api.py",
            '"""Public API for searching inventory items."""\n\n'
            "from sample_app.orders.service import find_order_item\n\n"
            "def find_item(item_id: int) -> dict:\n"
            "    return find_order_item(item_id)\n",
        )
        _write(
            project,
            "sample_app/orders/__init__.py",
            '"""Order workflows for the sample application."""\n',
        )
        _write(
            project,
            "sample_app/orders/service.py",
            '"""Coordinates order item lookup and fulfillment."""\n\n'
            "from sample_app.repository import load_item\n\n"
            "def find_order_item(item_id: int) -> dict:\n"
            "    return load_item(item_id)\n",
        )
        _write(
            project,
            "sample_app/repository.py",
            '"""Loads inventory records from storage."""\n\n'
            "def load_item(item_id: int) -> dict:\n"
            '    return {"id": item_id}\n',
        )
        _write(
            project,
            "main.py",
            "from sample_app.api import find_item\n\n"
            "def main() -> dict:\n"
            "    return find_item(1)\n",
        )

        output = root / "reports" / "module-guide.md"
        command = [
            sys.executable,
            "-m",
            "atlas",
            "module-guide",
            str(project),
            "--output",
            str(output),
        ]
        environment = os.environ.copy()
        environment["PYTHONPATH"] = os.pathsep.join(
            part
            for part in (str(REPOSITORY), environment.get("PYTHONPATH", ""))
            if part
        )
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["TMPDIR"] = str(root)
        result = subprocess.run(
            command,
            cwd=root,
            env=environment,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        if result.returncode:
            raise RuntimeError(
                f"命令失败（{result.returncode}）：{' '.join(command)}\n"
                f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            )
        if not output.is_file():
            raise AssertionError("module-guide --output 没有写出指南")

        guide = output.read_text(encoding="utf-8")
        if not guide.lstrip().startswith("#"):
            raise AssertionError(f"导出的模块指南不是 Markdown：\n{guide}")
        for expected in (
            "sample_app",
            "sample_app.orders",
            "Sample application for managing inventory orders",
            "sample_app/api.py",
            "sample_app/orders/service.py",
            "main.py:1",
        ):
            if expected not in guide:
                raise AssertionError(f"项目模块指南缺少 {expected!r}：\n{guide}")

    print("模块指南冒烟通过：项目层级、用途、关键文件、入口与 Markdown 导出。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
