"""通过真实 Git 仓库冒烟检查模块风险热图 CLI。"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _git(repository: Path, *arguments: str, date: str | None = None) -> str:
    environment = os.environ.copy()
    if date is not None:
        environment["GIT_AUTHOR_DATE"] = date
        environment["GIT_COMMITTER_DATE"] = date
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    )
    return result.stdout.strip()


def _commit(repository: Path, message: str, date: str) -> None:
    _git(repository, "add", "-A")
    _git(repository, "commit", "--quiet", "-m", message, date=date)


def _write(repository: Path, relative_path: str, content: str) -> None:
    target = repository / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _initialize_repository(repository: Path) -> None:
    repository.mkdir()
    _git(repository, "init", "--quiet")
    _git(repository, "config", "user.name", "Atlas Smoke")
    _git(repository, "config", "user.email", "atlas-smoke@example.invalid")

    _write(repository, "app/__init__.py", "")
    _write(
        repository,
        "app/zeta_core.py",
        "REVISION = 1\n\ndef normalize(value):\n    return str(value).strip()\n",
    )
    _write(
        repository,
        "app/service.py",
        "from app.zeta_core import normalize\n\n"
        "def serve(value):\n"
        "    return normalize(value)\n",
    )
    _write(
        repository,
        "app/api.py",
        "from app.service import serve\n"
        "from app.zeta_core import normalize\n\n"
        "def request(value):\n"
        "    return serve(normalize(value))\n",
    )
    _write(
        repository,
        "app/reporting.py",
        "from app.zeta_core import normalize\n\n"
        "def report(value):\n"
        "    return normalize(value)\n",
    )
    _write(
        repository,
        "app/alpha_leaf.py",
        "REVISION = 1\n\ndef describe(value):\n    return str(value)\n",
    )
    _commit(repository, "建立多模块依赖", "2024-01-01T12:00:00+00:00")

    _write(
        repository,
        "app/zeta_core.py",
        "REVISION = 2\n\n"
        "def normalize(value):\n"
        "    return str(value).strip().lower()\n",
    )
    _write(
        repository,
        "app/service.py",
        "from app.zeta_core import normalize\n\n"
        "def serve(value):\n"
        "    return normalize(value)\n\n"
        "def status():\n"
        '    return "ready"\n',
    )
    _commit(repository, "调整核心与服务模块", "2024-01-03T12:00:00+00:00")

    _write(
        repository,
        "app/zeta_core.py",
        "REVISION = 3\n\n"
        "def normalize(value):\n"
        "    return str(value).strip().casefold()\n",
    )
    _write(
        repository,
        "app/api.py",
        "from app.service import serve\n"
        "from app.zeta_core import normalize\n\n"
        "def request(value):\n"
        "    return serve(normalize(value))\n\n"
        "def health():\n"
        '    return "ok"\n',
    )
    _commit(repository, "更新核心与 API 模块", "2024-01-05T12:00:00+00:00")

    _write(
        repository,
        "app/zeta_core.py",
        "REVISION = 4\n\n"
        "def normalize(value):\n"
        '    return str(value).strip().casefold().replace(" ", "-")\n',
    )
    _commit(repository, "再次调整核心模块", "2024-01-08T12:00:00+00:00")

    _write(
        repository,
        "app/alpha_leaf.py",
        'REVISION = 2\n\ndef describe(value):\n    return f"item: {value}"\n',
    )
    _commit(repository, "调整低风险叶模块", "2024-01-12T12:00:00+00:00")


def _run_cli(*arguments: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "atlas", "module-risk-heatmap", *arguments]
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode:
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _assert_title(report: str, label: str) -> None:
    if "模块风险热力图" not in report and "模块风险热图" not in report:
        raise AssertionError(f"{label} 缺少模块风险热图标题：\n{report}")


def _assert_risk_order(report: str) -> None:
    _assert_title(report, "文本报告")
    high_risk = report.find("app.zeta_core")
    low_risk = report.find("app.alpha_leaf")
    if high_risk < 0 or low_risk < 0:
        raise AssertionError(f"文本热图缺少预期模块：\n{report}")
    if high_risk >= low_risk:
        raise AssertionError(
            "高提交频率且被多个模块依赖的 app.zeta_core 应排在低风险 "
            f"app.alpha_leaf 之前：\n{report}"
        )
    expected_core_result = (
        "风险分：12；提交频率：4 次；依赖复杂度：3 （依赖 0，被依赖 3）"
    )
    if expected_core_result not in report:
        raise AssertionError(
            f"真实提交与依赖索引未得到预期的核心模块风险结果：\n{report}"
        )


def _commit_frequency(report: str, module: str) -> int:
    lines = report.splitlines()
    for index, line in enumerate(lines[:-1]):
        if module not in line:
            continue
        match = re.search(r"提交频率：(\d+) 次", lines[index + 1])
        if match:
            return int(match.group(1))
    raise AssertionError(f"文本热图没有报告 {module} 的提交频率：\n{report}")


def main() -> int:
    temporary_root = Path(tempfile.mkdtemp(prefix="atlas-module-risk-heatmap-"))
    try:
        project = temporary_root / "project"
        _initialize_repository(project)

        full_report = _run_cli(str(project), "--format", "text").stdout
        _assert_risk_order(full_report)

        filtered_report = _run_cli(
            str(project),
            "--since",
            "2024-01-05",
            "--until",
            "2024-01-08",
            "--format",
            "text",
        ).stdout
        _assert_title(filtered_report, "日期过滤报告")
        if _commit_frequency(full_report, "app.zeta_core") != 4:
            raise AssertionError(f"全历史应统计核心模块的 4 次提交：\n{full_report}")
        if _commit_frequency(filtered_report, "app.zeta_core") != 2:
            raise AssertionError(
                f"2024-01-05 至 2024-01-08 应包含两次核心模块提交：\n{filtered_report}"
            )
        if _commit_frequency(filtered_report, "app.alpha_leaf") != 0:
            raise AssertionError(
                f"日期范围外的 app.alpha_leaf 不应有提交频率：\n{filtered_report}"
            )

        late_report = _run_cli(
            str(project),
            "--since",
            "2024-01-12",
            "--until",
            "2024-01-12",
            "--format",
            "text",
        ).stdout
        _assert_title(late_report, "单日过滤报告")
        if _commit_frequency(late_report, "app.zeta_core") != 0:
            raise AssertionError(
                f"2024-01-12 不应包含 app.zeta_core 的提交：\n{late_report}"
            )
        if _commit_frequency(late_report, "app.alpha_leaf") != 1:
            raise AssertionError(
                f"2024-01-12 应包含 app.alpha_leaf 的一次提交：\n{late_report}"
            )

        markdown_path = temporary_root / "reports" / "module-risk-heatmap.md"
        _run_cli(
            str(project),
            "--since",
            "2024-01-01",
            "--until",
            "2024-01-12",
            "--format",
            "markdown",
            "--out",
            str(markdown_path),
        )
        if not markdown_path.is_file():
            raise AssertionError("--format markdown --out 没有写出报告")
        markdown = markdown_path.read_text(encoding="utf-8")
        first_line = markdown.lstrip().splitlines()[0] if markdown.strip() else ""
        if not first_line.startswith("# ") or not any(
            title in first_line for title in ("模块风险热力图", "模块风险热图")
        ):
            raise AssertionError(f"Markdown 报告标题不正确：{first_line!r}")
        if "| 排名 | 模块 | 路径 | 提交频率 | 依赖复杂度 | 风险分 |" not in markdown:
            raise AssertionError(f"Markdown 报告缺少热图表格标题：\n{markdown}")
        expected_core_row = (
            "| 1 | app.zeta_core | `app/zeta_core.py` | 4 | "
            "3 （依赖 0，被依赖 3） | 12 |"
        )
        if expected_core_row not in markdown:
            raise AssertionError(
                f"Markdown 导出未保留预期的依赖复杂度和风险分：\n{markdown}"
            )
        for module in ("app.zeta_core", "app.alpha_leaf"):
            if module not in markdown:
                raise AssertionError(f"Markdown 报告缺少 {module}：\n{markdown}")
        if markdown.find("app.zeta_core") >= markdown.find("app.alpha_leaf"):
            raise AssertionError(f"Markdown 风险排序不正确：\n{markdown}")
    finally:
        shutil.rmtree(temporary_root, ignore_errors=True)

    print("模块风险热力图冒烟通过：风险排序、日期过滤和 Markdown 导出均已核对。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
