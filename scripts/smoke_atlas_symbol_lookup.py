"""通过正式 CLI 验证 Python 与 Rust 符号名称查询。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
PROJECT = REPOSITORY / "examples" / "symbol_lookup" / "project"
QUERY = "calculate_total"


def _environment() -> dict[str, str]:
    environment = {
        name: value for name, value in os.environ.items() if not name.startswith("GIT_")
    }
    environment["GIT_CONFIG_GLOBAL"] = os.devnull
    environment["GIT_CONFIG_NOSYSTEM"] = "1"
    environment["PYTHONPATH"] = os.pathsep.join(
        part
        for part in (
            str(REPOSITORY),
            str(REPOSITORY / "src"),
            environment.get("PYTHONPATH", ""),
        )
        if part
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return environment


def _run_cli(directory: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "atlas", *arguments]
    result = subprocess.run(
        command,
        cwd=directory,
        env=_environment(),
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    if result.returncode:
        rendered = " ".join(command)
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{rendered}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-symbol-lookup-") as temporary:
        atlas = Path(temporary) / "atlas"
        scan = _run_cli(
            REPOSITORY,
            "scan",
            str(PROJECT),
            "--out",
            str(atlas),
        )
        if not (atlas / "index.json").is_file():
            raise AssertionError(f"scan 未生成索引：\n{scan.stdout}{scan.stderr}")
        print("[通过] 正式 CLI 已为示例项目生成索引")

        result = _run_cli(
            REPOSITORY,
            "symbol-query",
            QUERY,
            "--atlas",
            str(atlas),
            "--kind",
            "function",
            "--exact",
            "--format",
            "json",
        )
        payload = json.loads(result.stdout)
        report = payload.get("data")
        if not isinstance(report, dict) or report.get("match_count") != 2:
            raise AssertionError(f"应找到 Python 与 Rust 两个定义：\n{result.stdout}")
        results = {item.get("path"): item for item in report.get("results", [])}
        expected = {
            "pricing.py": (1, "python"),
            "src/lib.rs": (1, "rust"),
        }
        if set(results) != set(expected):
            raise AssertionError(f"定义文件不正确：{results!r}")
        for path, (line, language) in expected.items():
            if results[path].get("line") != line:
                raise AssertionError(f"{path} 定义行号不正确：{results[path]!r}")
            if results[path].get("language") != language:
                raise AssertionError(f"{path} 语言不正确：{results[path]!r}")
        print("[通过] JSON 查询定位 Python 与 Rust 定义，路径、行号和语言均正确")

        text_result = _run_cli(
            REPOSITORY,
            "symbol-query",
            QUERY,
            "--atlas",
            str(atlas),
            "--kind",
            "function",
            "--exact",
        )
        for expected_text in (
            "pricing.py:1  [语言：Python]",
            "src/lib.rs:1  [语言：Rust]",
        ):
            if expected_text not in text_result.stdout:
                raise AssertionError(
                    f"文本输出缺少 {expected_text!r}：\n{text_result.stdout}"
                )
        print("[通过] 文本查询输出两个定义的文件、行号和语言")

        no_match = _run_cli(
            REPOSITORY,
            "symbol-query",
            "missing_symbol",
            "--atlas",
            str(atlas),
            "--exact",
        )
        if "没有找到" not in no_match.stdout or "missing_symbol" not in no_match.stdout:
            raise AssertionError(f"无匹配查询提示不正确：\n{no_match.stdout}")
        print("[通过] 无匹配查询显示简体中文提示")

    print("符号查找冒烟通过：真实 CLI 已验证 Python 与 Rust 定义及无匹配结果。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
