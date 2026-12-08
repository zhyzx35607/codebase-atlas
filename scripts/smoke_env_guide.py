"""对 env-guide CLI 做一次精简的真实进程冒烟检查。"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "examples" / "env_guide"
OUTPUT = ROOT / ".tmp" / "env-guide"
EXPECTED_DEFAULTS = {
    "ATLAS_SERVICE_NAME": "Atlas 示例服务",
    "ATLAS_TIMEOUT": "15",
    "ATLAS_DATABASE_HOST": "127.0.0.1",
    "ATLAS_LOG_LEVEL": "INFO",
}
KNOWN_VARIABLES = (
    *EXPECTED_DEFAULTS,
    "ATLAS_DATABASE_PORT",
    "ATLAS_TENANT_PREFIX",
    "ATLAS_LOG_LEVEL",
)
SOURCE_DEFAULTS = (
    *EXPECTED_DEFAULTS.values(),
    "ATLAS",
    "示例租户",
    "WARNING",
)


def _line_numbers(source: str, needle: str) -> list[int]:
    numbers = [
        number for number, line in enumerate(source.splitlines(), 1) if needle in line
    ]
    if not numbers:
        raise AssertionError(f"示例缺少预期读取语句：{needle}")
    return numbers


def _command() -> list[str]:
    atlas = shutil.which("atlas")
    if atlas:
        return [atlas]
    # 支持从源码检出目录运行脚本，同时仍调用正式 CLI 入口。
    return [sys.executable, "-m", "codebase_atlas"]


def _run(secret: str) -> tuple[str, str, str]:
    environment = os.environ.copy()
    for variable in KNOWN_VARIABLES:
        environment[variable] = f"{secret}_{variable}"
    environment["ATLAS_RUNTIME_ONLY_SECRET"] = secret
    cli = _command()
    if cli[1:3] == ["-m", "codebase_atlas"]:
        source_path = str(ROOT / "src")
        environment["PYTHONPATH"] = os.pathsep.join(
            part for part in (source_path, environment.get("PYTHONPATH", "")) if part
        )
    command = [*cli, "env-guide", str(PROJECT), "--output", str(OUTPUT)]
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    html = (OUTPUT / "index.html").read_text(encoding="utf-8")
    env_example = (OUTPUT / ".env.example").read_text(encoding="utf-8")
    return result.stdout, html, env_example


def main() -> int:
    if not PROJECT.is_dir():
        raise SystemExit(f"找不到示例项目：{PROJECT}")

    settings_source = (PROJECT / "settings.py").read_text(encoding="utf-8")
    expected_locations = {
        "ATLAS_SERVICE_NAME": _line_numbers(settings_source, '"ATLAS_SERVICE_NAME"'),
        "ATLAS_TIMEOUT": _line_numbers(settings_source, '"ATLAS_TIMEOUT"'),
        "ATLAS_DATABASE_HOST": _line_numbers(settings_source, '"ATLAS_DATABASE_HOST"'),
        "ATLAS_DATABASE_PORT": _line_numbers(settings_source, '"ATLAS_DATABASE_PORT"'),
        "ATLAS_LOG_LEVEL": _line_numbers(settings_source, '"ATLAS_LOG_LEVEL"'),
    }

    terminal, html, env_example = _run("ENV_GUIDE_SMOKE_ONE")
    second_terminal, second_html, second_env_example = _run("ENV_GUIDE_SMOKE_TWO")
    for rendered in (
        terminal,
        html,
        env_example,
        second_terminal,
        second_html,
        second_env_example,
    ):
        if "ENV_GUIDE_SMOKE_" in rendered:
            raise AssertionError("报告泄露了进程环境中的测试秘密值")

    for name, default in EXPECTED_DEFAULTS.items():
        if name not in terminal or default not in terminal:
            raise AssertionError(f"终端清单缺少 {name} 或其源码默认值 {default}")
        if name not in html or default not in html:
            raise AssertionError(f"HTML 指南缺少 {name} 或其源码默认值 {default}")
        if default in env_example or default in second_env_example:
            raise AssertionError(f".env.example 不应把源码默认值写成配置值：{name}")

    for name in dict.fromkeys(KNOWN_VARIABLES):
        if name not in terminal or name not in html:
            raise AssertionError(f"报告缺少环境变量 {name}")
    dynamic_name = re.compile(r"(?<![A-Z0-9_])ATLAS_TENANT(?![A-Z0-9_])")
    if dynamic_name.search(terminal) or dynamic_name.search(html):
        raise AssertionError("动态拼接的变量名不应伪装成静态变量名")
    if "无法静态确定" not in terminal or "无法静态确定" not in html:
        raise AssertionError("报告没有明确标记动态变量名无法静态确定")
    for default in ("WARNING", "示例租户"):
        if default not in terminal or default not in html:
            raise AssertionError(f"报告缺少源码字面量默认值 {default}")

    assignments = {
        line.partition("=")[0]: line.partition("=")[2]
        for line in env_example.splitlines()
        if line and not line.startswith("#") and "=" in line
    }
    for name in dict.fromkeys(KNOWN_VARIABLES):
        if env_example.count(f"{name}=") != 1:
            raise AssertionError(f".env.example 中 {name} 应只出现一次")
    for default in SOURCE_DEFAULTS:
        if default in assignments.values():
            raise AssertionError(f".env.example 不应把源码默认值写成配置值：{default}")
    if env_example != second_env_example:
        raise AssertionError("更换进程环境值后，.env.example 输出发生变化")

    for name, lines in expected_locations.items():
        for line in lines:
            location = f"settings.py:{line}"
            if location not in terminal:
                raise AssertionError(f"终端清单没有显示源码位置 {location}（{name}）")
            if not re.search(rf'href="[^"]*settings\.py#L{line}"', html):
                raise AssertionError(f"HTML 指南没有可点击的源码行链接 {location}")

    log_lines = re.findall(r"settings\.py:(\d+)", terminal)
    if any(
        log_lines.count(str(line)) == 0
        for line in expected_locations["ATLAS_LOG_LEVEL"]
    ):
        raise AssertionError("重复读取的 ATLAS_LOG_LEVEL 没有保留两个源码位置")

    print(
        "env-guide CLI 冒烟检查通过：变量、默认值、动态名称、源码链接和环境值隔离均正常。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
