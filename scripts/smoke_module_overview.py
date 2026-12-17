"""通过真实 Atlas CLI 冒烟检查多语言模块概览。"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
EXPECTED_TERMINAL = """模块概览
文件：5 个；模块：2 个

语言统计：
- Python：3 个文件
- Rust：2 个文件

模块统计：
- app：3 个文件（Python 3 个）
- rust：2 个文件（Rust 2 个）
"""
EXPECTED_MARKDOWN = """# 模块概览

- 文件：5 个
- 模块：2 个

## 语言统计

| 语言 | 文件数 |
| --- | ---: |
| Python | 3 |
| Rust | 2 |

## 模块统计

| 模块 / 包 | 文件数 | 语言文件数 |
| --- | ---: | --- |
| app | 3 | Python 3 个 |
| rust | 2 | Rust 2 个 |
"""


def _write(project: Path, relative_path: str, content: str) -> None:
    target = project / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _run_cli(
    directory: Path, *arguments: str, check: bool = True
) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "atlas", *arguments]
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(REPOSITORY), environment.get("PYTHONPATH", "")) if part
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["TMPDIR"] = str(directory)
    result = subprocess.run(
        command,
        cwd=directory,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if check and result.returncode:
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-module-overview-") as temporary:
        temporary_root = Path(temporary)
        project = temporary_root / "sample-project"
        project.mkdir()
        subprocess.run(
            ["git", "init", "--quiet", str(project)],
            cwd=temporary_root,
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
        _write(project, "app/__init__.py", '"""Sample application package."""\n')
        _write(
            project,
            "app/api.py",
            "def get_item(item_id: int) -> int:\n    return item_id\n",
        )
        _write(
            project,
            "app/storage.py",
            "def load_item(item_id: int) -> int:\n    return item_id\n",
        )
        _write(
            project, "rust/Cargo.toml", '[package]\nname = "rust"\nversion = "0.1.0"\n'
        )
        _write(
            project,
            "rust/src/lib.rs",
            "pub mod engine;\npub fn run() { engine::execute(); }\n",
        )
        _write(project, "rust/src/engine.rs", "pub fn execute() {}\n")

        atlas_index = temporary_root / "atlas-index"
        _run_cli(temporary_root, "scan", str(project), "--out", str(atlas_index))
        index_path = atlas_index / "index.json"
        original_index = index_path.read_bytes()
        original_mtime = index_path.stat().st_mtime_ns
        project.rename(temporary_root / "moved-project")

        terminal = _run_cli(
            temporary_root, "module-overview", "--atlas", str(atlas_index)
        ).stdout
        if terminal != EXPECTED_TERMINAL:
            raise AssertionError(f"终端模块概览与预期不符：\n{terminal}")

        markdown_path = temporary_root / "reports" / "module-overview.md"
        _run_cli(
            temporary_root,
            "module-overview",
            "--atlas",
            str(index_path),
            "--output",
            str(markdown_path),
        )
        if not markdown_path.is_file():
            raise AssertionError("module-overview --output 没有写出 Markdown 报告")
        markdown = markdown_path.read_text(encoding="utf-8")
        if markdown != EXPECTED_MARKDOWN:
            raise AssertionError(f"Markdown 模块概览与预期不符：\n{markdown}")
        if (
            index_path.read_bytes() != original_index
            or index_path.stat().st_mtime_ns != original_mtime
        ):
            raise AssertionError("module-overview 不应改写已有索引")

        missing_index = temporary_root / "missing-index"
        missing = _run_cli(
            temporary_root,
            "module-overview",
            "--atlas",
            str(missing_index),
            check=False,
        )
        error = f"{missing.stdout}\n{missing.stderr}"
        if missing.returncode == 0:
            raise AssertionError("缺失索引时 module-overview 应返回失败")
        if "请先运行 `atlas scan" not in error:
            raise AssertionError(f"缺失索引错误应提示先运行 scan：\n{error}")
        if missing_index.exists():
            raise AssertionError("缺失索引时 module-overview 不应自动创建索引")

    print(
        "模块概览冒烟通过：Git 样例、全局/包语言统计、Markdown、只读索引与缺失索引提示。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
