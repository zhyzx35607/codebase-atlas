"""在临时项目中通过真实 CLI 冒烟检查符号查询及调用位置。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPOSITORY = Path(__file__).resolve().parents[1]
QUERY = "lookup"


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
            f"stdout:\n{result.stdout}\n"
            f"stderr:\n{result.stderr}"
        )
    return result


def _write_fixture(project: Path) -> None:
    package = project / "sample_app"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "alpha.py").write_text(
        "def lookup(value):\n    return value + 1\n",
        encoding="utf-8",
    )
    (package / "beta.py").write_text(
        "def lookup(value):\n    return value - 1\n",
        encoding="utf-8",
    )
    (package / "consumer.py").write_text(
        "from sample_app.alpha import lookup as alpha_lookup\n"
        "from sample_app.beta import lookup as beta_lookup\n"
        "\n"
        "def run(value):\n"
        "    first = alpha_lookup(value)\n"
        "    second = alpha_lookup(value + 2)\n"
        "    return first + second + beta_lookup(value)\n",
        encoding="utf-8",
    )


def _assert_lookup(report_text: str) -> None:
    try:
        payload: dict[str, Any] = json.loads(report_text)
    except json.JSONDecodeError as error:
        raise AssertionError(
            f"symbol-query 未输出有效 JSON：\n{report_text}"
        ) from error

    if payload.get("schema") != "codebase-atlas.symbol-query.v1":
        raise AssertionError(f"symbol-query JSON 缺少版本标识：\n{report_text}")
    report = payload.get("data")
    if not isinstance(report, dict):
        raise TypeError(f"symbol-query JSON 缺少 data 对象：\n{report_text}")
    if report.get("query") != QUERY or report.get("kind") != "function":
        raise AssertionError(f"symbol-query 查询词或类型筛选错误：\n{report_text}")
    if report.get("with_calls") is not True or report.get("exact") is not True:
        raise AssertionError(f"symbol-query 未标记已附加调用位置：\n{report_text}")

    results = report.get("results")
    if (
        not isinstance(results, list)
        or len(results) != 2
        or report.get("match_count") != 2
    ):
        raise AssertionError(f"应找到两个同名 lookup 定义：\n{report_text}")
    by_path = {result.get("path"): result for result in results}
    expected_paths = {"sample_app/alpha.py", "sample_app/beta.py"}
    if set(by_path) != expected_paths:
        raise AssertionError(f"同名定义路径不正确：{results!r}")

    alpha = by_path["sample_app/alpha.py"]
    beta = by_path["sample_app/beta.py"]
    if alpha.get("line") != 1 or beta.get("line") != 1:
        raise AssertionError(f"定义行号不正确：{results!r}")
    if not alpha.get("id") or not beta.get("id") or alpha["id"] == beta["id"]:
        raise AssertionError(f"同名定义未保持不同符号 ID：{results!r}")

    expected_calls = (
        (alpha, [(5, "alpha_lookup(value)"), (6, "alpha_lookup(value + 2)")]),
        (beta, [(7, "beta_lookup(value)")]),
    )
    for result, expected in expected_calls:
        calls = result.get("calls")
        if not isinstance(calls, list) or len(calls) != len(expected):
            raise AssertionError(
                f"{result['path']} 的静态调用位置数量不正确：{result!r}"
            )
        for call, (line, source) in zip(calls, expected, strict=True):
            caller = call.get("caller")
            if (
                call.get("path") != "sample_app/consumer.py"
                or call.get("line") != line
                or call.get("source") != source
                or call.get("confidence") != "static"
                or not isinstance(caller, dict)
                or caller.get("name") != "run"
                or caller.get("qualname") != "run"
                or caller.get("path") != "sample_app/consumer.py"
                or caller.get("line") != 4
            ):
                raise AssertionError(f"调用位置或调用者信息不正确：{call!r}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-symbol-lookup-") as temporary:
        project = Path(temporary) / "project"
        project.mkdir()
        _write_fixture(project)
        subprocess.run(
            ["git", "init", "--quiet"],
            cwd=project,
            env=_environment(),
            check=True,
            timeout=30,
        )
        atlas = Path(temporary) / "atlas"

        _run_cli(project, "scan", str(project), "--out", str(atlas))
        if not (atlas / "index.json").is_file():
            raise AssertionError("scan 没有生成 atlas/index.json")
        print("[通过] 已在临时 Git 仓库运行真实 CLI scan，生成 atlas/index.json")

        result = _run_cli(
            project,
            "symbol-query",
            QUERY,
            "--atlas",
            str(atlas),
            "--kind",
            "function",
            "--exact",
            "--calls",
            "--format",
            "json",
        )
        _assert_lookup(result.stdout)
        print("[通过] 精确查询命中两个同名定义，行号及多个静态调用位置均准确")

        no_match = _run_cli(
            project,
            "symbol-query",
            "missing_lookup",
            "--atlas",
            str(atlas),
            "--exact",
        )
        if "没有找到" not in no_match.stdout or "missing_lookup" not in no_match.stdout:
            raise AssertionError(f"无匹配查询未给出简体中文提示：\n{no_match.stdout}")
        print("[通过] 无匹配查询显示简体中文提示")

    print("符号查询冒烟通过：临时 Git 仓库中的真实 CLI 命中、调用和无匹配验证。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
