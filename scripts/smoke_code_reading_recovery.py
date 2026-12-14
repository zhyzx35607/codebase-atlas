"""通过正式 CLI 核验扫描、源码定位和离线阅读路线。"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = """\
def recovery_parse_order(raw):
    return {"id": raw, "status": "RECOVERY_ORDER_SOURCE_SENTINEL"}

class RecoveryOrderService:
    def submit(self, raw):
        return recovery_parse_order(raw)

def recovery_checkpoint():
    return "RECOVERY_RANGE_SOURCE_SENTINEL"
"""


def _run(command: list[str], environment: dict[str, str]) -> str:
    print(f"执行：{shlex.join(command)}", flush=True)
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    print(f"退出码：{result.returncode}", flush=True)
    if result.stdout:
        print(result.stdout.rstrip(), flush=True)
    if result.stderr:
        print(f"标准错误：\n{result.stderr.rstrip()}", flush=True)
    result.check_returncode()
    return result.stdout


def _require(rendered: str, expected: str, context: str) -> None:
    if expected not in rendered:
        raise AssertionError(f"{context}缺少预期内容：{expected}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="真实运行 CLI，核验临时 Git 项目的扫描、源码定位和阅读路线。",
        epilog="临时文件遵循 TMPDIR，运行结束后自动清理；无需网络、浏览器或固定等待。",
        add_help=False,
    )
    parser.add_argument("-h", "--help", action="help", help="显示帮助并退出")
    parser.parse_args()

    tmpdir = os.environ.get("TMPDIR")
    if not tmpdir:
        raise SystemExit("请先将 TMPDIR 设为仓库外的专用临时目录")

    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(ROOT / "src"), environment.get("PYTHONPATH", "")) if part
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["PYTHONUTF8"] = "1"
    cli = [sys.executable, "-m", "codebase_atlas"]

    with tempfile.TemporaryDirectory(
        prefix="atlas-code-reading-", dir=tmpdir
    ) as temporary:
        project = Path(temporary) / "sample-project"
        project.mkdir()
        (project / "orders.py").write_text(SOURCE, encoding="utf-8")
        _run(["git", "init", "--quiet", str(project)], environment)
        git = ["git", "-C", str(project)]
        _run([*git, "add", "orders.py"], environment)
        _run(
            [
                *git,
                "-c",
                "user.name=Atlas 冒烟检查",
                "-c",
                "user.email=atlas-smoke@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "commit",
                "--quiet",
                "-m",
                "新增源码阅读示例",
            ],
            environment,
        )

        atlas_directory = project / ".atlas"
        scanned = _run(
            [*cli, "scan", str(project), "--out", str(atlas_directory)],
            environment,
        )
        _require(scanned, "Indexed", "扫描输出")
        index = json.loads((atlas_directory / "index.json").read_text(encoding="utf-8"))
        if not index.get("symbols"):
            raise AssertionError("扫描索引中没有符号")

        lines = SOURCE.splitlines()
        function_start = lines.index("def recovery_parse_order(raw):") + 1
        class_start = lines.index("class RecoveryOrderService:") + 1
        range_start = lines.index("def recovery_checkpoint():") + 1
        targets = (
            (
                "recovery_parse_order",
                function_start,
                function_start + 1,
                "从函数入口理解订单解析。",
            ),
            (
                "RecoveryOrderService",
                class_start,
                class_start + 2,
                "沿核心类查看订单提交。",
            ),
            ("关键源码片段", range_start, range_start + 1, "按源码行范围核验检查点。"),
        )
        for symbol, start, _, _ in targets[:2]:
            searched = _run(
                [*cli, "search", symbol, "--atlas", str(atlas_directory)], environment
            )
            _require(searched, symbol, "符号搜索输出")
            _require(searched, f"orders.py:{start}", "符号源码定位")

        tour = "recovery-onboarding"
        _run([*cli, "tour", "create", str(project), tour], environment)
        for title, start, end, explanation in targets:
            target = (
                ["--file", "orders.py", "--start", str(start), "--end", str(end)]
                if title == "关键源码片段"
                else ["--symbol", title]
            )
            _run(
                [
                    *cli,
                    "tour",
                    "add",
                    str(project),
                    tour,
                    *target,
                    "--title",
                    title,
                    "--explanation",
                    explanation,
                ],
                environment,
            )

        listed = _run([*cli, "tour", "list", str(project), tour], environment)
        _require(listed, "（3 步）", "阅读路线清单")
        output = Path(temporary) / "reading-tour.html"
        _run(
            [*cli, "tour", "export", str(project), tour, "--out", str(output)],
            environment,
        )
        page = output.read_text(encoding="utf-8")
        for title, start, end, explanation in targets:
            for content in (title, explanation, f"orders.py:{start}-{end}"):
                _require(listed, content, "阅读路线清单")
                _require(page, content, "离线阅读页")
        for content in (
            "RECOVERY_ORDER_SOURCE_SENTINEL",
            "RECOVERY_RANGE_SOURCE_SENTINEL",
            "Git 修改历史",
            "新增源码阅读示例",
        ):
            _require(page, content, "离线源码内容")
        if re.search(r"(?:src|href)\s*=\s*[\"\'](?:https?:)?//", page, re.IGNORECASE):
            raise AssertionError("离线阅读页引用了外部资源")

    print(
        "代码阅读恢复冒烟通过：扫描、符号定位、函数/类/行范围、中文讲解、源码摘录及 Git 历史均正常。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
