"""Verify an installed Atlas CLI locates source in a temporary Git project."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
SYMBOL_NAME = "recover_current_pytest_root_cause"
SOURCE_PATH = Path("src/recovery.py")
SOURCE = f'def {SYMBOL_NAME}():\n    return "verified"\n'


def _run(
    command: list[str], *, cwd: Path, environment: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=cwd,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
    )
    rendered = shlex.join(command)
    print(f"命令：{rendered}")
    print(f"退出码：{result.returncode}")
    print("标准输出：")
    print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    print("标准错误：")
    print(result.stderr, end="" if result.stderr.endswith("\n") else "\n")
    if result.returncode:
        raise RuntimeError(
            f"命令失败：{rendered}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _git(project: Path, environment: dict[str, str], *arguments: str) -> str:
    return _run(
        ["git", "-C", str(project), *arguments],
        cwd=project.parent,
        environment=environment,
    ).stdout.strip()


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-current-cli-recovery-", dir=temporary_root
    ) as temporary:
        root = Path(temporary)
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        environment.pop("PYTHONHOME", None)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["PYTHONNOUSERSITE"] = "1"
        environment["UV_CACHE_DIR"] = str(root / "uv-cache")
        environment["PIP_CACHE_DIR"] = str(root / "pip-cache")
        for variable in ("TMPDIR", "TEMP", "TMP"):
            environment[variable] = str(root)

        distribution = root / "分发包"
        _run(
            ["uv", "build", "--out-dir", str(distribution)],
            cwd=REPOSITORY,
            environment=environment,
        )
        wheels = sorted(distribution.glob("codebase_atlas-*.whl"))
        if len(wheels) != 1:
            raise AssertionError(f"预期构建一个 wheel，实际找到：{wheels!r}")

        virtual_environment = root / "隔离环境"
        _run(
            [sys.executable, "-m", "venv", str(virtual_environment)],
            cwd=root,
            environment=environment,
        )
        scripts = virtual_environment / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        atlas = scripts / ("atlas.exe" if os.name == "nt" else "atlas")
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
        if not atlas.is_file():
            raise AssertionError(f"安装后没有生成正式 CLI 入口：{atlas}")

        project = root / "示例 Python 仓库"
        source_file = project / SOURCE_PATH
        source_file.parent.mkdir(parents=True)
        source_file.write_text(SOURCE, encoding="utf-8")
        _git(project, environment, "init", "--quiet", "--template=")

        index_directory = root / "本地索引"
        _run(
            [str(atlas), "scan", str(project), "--out", str(index_directory)],
            cwd=root,
            environment=environment,
        )
        index_file = index_directory / "index.json"
        if not index_file.is_file():
            raise AssertionError(f"scan 没有生成索引：{index_file}")

        report_file = root / "源码定位.json"
        _run(
            [
                str(atlas),
                "search",
                SYMBOL_NAME,
                "--atlas",
                str(index_directory),
                "--kind",
                "function",
                "--format",
                "json",
                "--output",
                str(report_file),
            ],
            cwd=root,
            environment=environment,
        )
        if not report_file.is_file():
            raise AssertionError(f"search 没有生成报告：{report_file}")
        report = json.loads(report_file.read_text(encoding="utf-8"))
        print("正式 CLI 源码位置报告：")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        matches = [
            result
            for result in report["data"]["results"]
            if result["name"] == SYMBOL_NAME
        ]
        if len(matches) != 1:
            raise AssertionError(f"搜索结果没有唯一定位目标符号：{matches!r}")

        match = matches[0]
        located_file = (project / match["path"]).resolve()
        source_lines = source_file.read_text(encoding="utf-8").splitlines()
        line = match["line"]
        if (
            located_file != source_file.resolve()
            or line != 1
            or source_lines[line - 1] != f"def {SYMBOL_NAME}():"
        ):
            raise AssertionError(f"搜索位置未对应样例源码：{match!r}")
        print(f"文件核对：{located_file}")
        print(f"源码核对：第 {line} 行为 {source_lines[line - 1]}")
        print(f"CLI 冒烟检查通过：{match['path']}:{line} 对应样例源码。")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
