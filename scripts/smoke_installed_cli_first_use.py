"""Verify first-use Atlas commands from a freshly installed package."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _run(
    command: list[str], *, cwd: Path, environment: dict[str, str], timeout: int = 180
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=cwd,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
    )
    rendered = shlex.join(command)
    print(f"命令：{rendered}")
    print(f"退出码：{result.returncode}")
    output = result.stdout.strip() or result.stderr.strip() or "（无输出）"
    output_lines = output.splitlines()
    summary_lines = output_lines[-4:] if "pip install" in rendered else output_lines[:5]
    for line in summary_lines:
        print(f"输出：{line}")
    if len(summary_lines) < len(output_lines):
        print(f"输出摘要：共 {len(output_lines)} 行")
    if result.returncode:
        raise RuntimeError(
            f"命令失败：{rendered}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _write(project: Path, relative_path: str, contents: str) -> None:
    target = project / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(contents, encoding="utf-8")


def _write_project(project: Path) -> None:
    _write(
        project,
        "shop/__init__.py",
        '"""示例商店的订单和商品查询模块。"""\n',
    )
    _write(
        project,
        "shop/api.py",
        '"""提供商店订单查询入口。"""\n\n'
        "from shop.orders.service import find_order_item\n\n"
        "def get_order_item(item_id: int) -> dict:\n"
        "    return find_order_item(item_id)\n",
    )
    _write(
        project,
        "shop/orders/__init__.py",
        '"""处理商店订单。"""\n',
    )
    _write(
        project,
        "shop/orders/service.py",
        '"""协调订单商品查询。"""\n\n'
        "from shop.repository import load_item\n\n"
        "def find_order_item(item_id: int) -> dict:\n"
        "    return load_item(item_id)\n",
    )
    _write(
        project,
        "shop/repository.py",
        '"""从存储读取商店商品。"""\n\n'
        "def load_item(item_id: int) -> dict:\n"
        '    return {"id": item_id}\n',
    )
    _write(
        project,
        "shop/unrelated.py",
        '"""与订单查询无关的独立模块。"""\n\n'
        "def format_receipt(value: str) -> str:\n"
        "    return value\n",
    )
    _write(
        project,
        "main.py",
        "from shop.api import get_order_item\n\n"
        "def main() -> dict:\n"
        "    return get_order_item(1)\n",
    )


def _assert_contains(contents: str, *expected: str) -> None:
    missing = [item for item in expected if item not in contents]
    if missing:
        raise AssertionError(f"报告缺少 {missing!r}：\n{contents}")


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-installed-cli-first-use-", dir=temporary_root
    ) as temporary:
        root = Path(temporary)
        if root == REPOSITORY:
            raise RuntimeError("临时工作目录不能是源码仓库根目录")

        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["UV_CACHE_DIR"] = str(root / "uv-cache")
        for variable in ("TMPDIR", "TEMP", "TMP"):
            environment[variable] = str(root)

        print(f"源码目录：{REPOSITORY}")
        print(f"源码目录外工作目录：{root}")
        print("子进程 PYTHONPATH：未设置")

        distribution_directory = root / "分发包"
        _run(
            [
                "uv",
                "build",
                "--out-dir",
                str(distribution_directory),
            ],
            cwd=REPOSITORY,
            environment=environment,
        )
        wheels = sorted(distribution_directory.glob("codebase_atlas-*.whl"))
        if len(wheels) != 1:
            raise AssertionError(f"预期构建一个 wheel，实际找到：{wheels!r}")

        virtual_environment = root / "venv"
        _run(
            [sys.executable, "-m", "venv", str(virtual_environment)],
            cwd=root,
            environment=environment,
        )
        windows = os.name == "nt"
        scripts = virtual_environment / ("Scripts" if windows else "bin")
        python = scripts / ("python.exe" if windows else "python")
        _run(
            [
                str(python),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-input",
                "--no-cache-dir",
                str(wheels[0]),
            ],
            cwd=root,
            environment=environment,
        )
        atlas = scripts / ("atlas.exe" if windows else "atlas")
        if not atlas.is_file():
            raise AssertionError(f"安装后没有生成 CLI 入口：{atlas}")
        print(f"安装后的正式命令路径：{atlas}")
        help_output = _run(
            [str(atlas), "--help"], cwd=root, environment=environment
        ).stdout
        _assert_contains(
            help_output,
            "module-guide",
            "change-impact-query",
            "为项目生成 Markdown 或 JSON 模块导览",
            "按文件或符号查询直接调用方和受影响模块",
        )
        guide_help = _run(
            [str(atlas), "module-guide", "--help"],
            cwd=root,
            environment=environment,
        ).stdout
        _assert_contains(guide_help, "项目目录", "报告路径")
        impact_help = _run(
            [str(atlas), "change-impact-query", "--help"],
            cwd=root,
            environment=environment,
        ).stdout
        _assert_contains(
            impact_help,
            "仓库目录",
            "项目内文件路径",
            "--markdown 报告路径",
            "同时导出 Markdown 报告",
        )

        project = root / "示例 项目"
        print(f"验收目标源码目录（含空格和中文）：{project}")
        _write_project(project)
        reports = root / "reports"
        guide_path = reports / "模块导览.md"
        _run(
            [str(atlas), "module-guide", str(project), "--output", str(guide_path)],
            cwd=root,
            environment=environment,
        )
        if not guide_path.is_file():
            raise AssertionError(f"module-guide 没有保存报告：{guide_path}")
        guide = guide_path.read_text(encoding="utf-8")
        _assert_contains(
            guide,
            "# 示例 项目 模块导览",
            "shop.orders",
            "示例商店的订单和商品查询模块",
            "shop/orders/service.py",
            "main.py:1",
        )
        print(f"导览报告落盘并通过内容核对：{guide_path}")
        print(
            "导览内容核对：# 示例 项目 模块导览；shop.orders；"
            "示例商店的订单和商品查询模块；shop/orders/service.py；main.py:1"
        )

        index_path = root / "本地 索引"
        _run(
            [
                str(atlas),
                "scan",
                str(project),
                "--out",
                str(index_path),
            ],
            cwd=root,
            environment=environment,
        )
        if not (index_path / "index.json").is_file():
            raise AssertionError(f"scan 没有生成索引：{index_path / 'index.json'}")

        impact_path = reports / "商品文件模块影响.md"
        _run(
            [
                str(atlas),
                "change-module-impact",
                "--repo",
                str(project),
                "--file",
                "shop/repository.py",
                "--atlas",
                str(index_path),
                "--format",
                "markdown",
                "--out",
                str(impact_path),
            ],
            cwd=root,
            environment=environment,
        )
        if not impact_path.is_file():
            raise AssertionError(f"change-module-impact 没有保存报告：{impact_path}")
        impact = impact_path.read_text(encoding="utf-8")
        _assert_contains(
            impact,
            "shop.repository",
            "shop.orders.service",
            "shop.api",
            "依赖路径：`shop.api` → `shop.orders.service` → `shop.repository`",
        )
        if "shop.unrelated" in impact:
            raise AssertionError(f"影响报告包含无关模块：\n{impact}")
        print(f"模块影响 Markdown 报告落盘并通过内容核对：{impact_path}")
        print(
            "真实依赖影响路径核对：shop.api → shop.orders.service → "
            "shop.repository；未包含无关模块 shop.unrelated"
        )

        query_path = reports / "商品文件影响查询.md"
        query = _run(
            [
                str(atlas),
                "change-impact-query",
                "--repo",
                str(project),
                "--file",
                "shop/repository.py",
                "--atlas",
                str(index_path),
                "--markdown",
                str(query_path),
            ],
            cwd=root,
            environment=environment,
        )
        if not query_path.is_file():
            raise AssertionError(f"change-impact-query 没有保存报告：{query_path}")
        query_markdown = query_path.read_text(encoding="utf-8")
        _assert_contains(
            query.stdout,
            "shop/repository.py",
            "shop.orders.service.find_order_item",
            "shop.orders.service",
            "shop.api",
        )
        _assert_contains(
            query_markdown,
            "shop/repository.py",
            "shop.orders.service.find_order_item",
            "shop.orders.service",
            "shop.api",
        )
        if "shop.unrelated" in query.stdout or "shop.unrelated" in query_markdown:
            raise AssertionError(
                f"影响查询误报无关模块：\n{query.stdout}\n{query_markdown}"
            )
        print(f"文件影响查询 Markdown 报告落盘并通过内容核对：{query_path}")
        print(
            "影响查询核对：shop.repository.py → "
            "shop.orders.service.find_order_item → shop.api；"
            "终端和落盘报告均已核对"
        )

    print("安装后首次使用验收通过；所有子命令退出码均为 0。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
