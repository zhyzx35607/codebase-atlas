"""用临时真实 Git 仓库验证目录贡献者报告。"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _git(repository: Path, *arguments: str, author: str | None = None) -> str:
    environment = os.environ.copy()
    if author is not None:
        environment.update(
            {
                "GIT_AUTHOR_NAME": author,
                "GIT_AUTHOR_EMAIL": f"{author}@example.invalid",
                "GIT_COMMITTER_NAME": author,
                "GIT_COMMITTER_EMAIL": f"{author}@example.invalid",
            }
        )
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=environment,
        timeout=60,
    )
    return result.stdout.strip()


def _commit(repository: Path, message: str, author: str, committed_at: str) -> None:
    _git(repository, "add", "--all")
    environment = os.environ.copy()
    environment.update(
        {
            "GIT_AUTHOR_NAME": author,
            "GIT_AUTHOR_EMAIL": f"{author}@example.invalid",
            "GIT_COMMITTER_NAME": author,
            "GIT_COMMITTER_EMAIL": f"{author}@example.invalid",
            "GIT_AUTHOR_DATE": committed_at,
            "GIT_COMMITTER_DATE": committed_at,
        }
    )
    subprocess.run(
        ["git", "-C", str(repository), "commit", "--quiet", "-m", message],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=environment,
        timeout=60,
    )


def _write(repository: Path, relative_path: str, content: str) -> None:
    target = repository / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _run_cli(repository: Path, *arguments: str) -> str:
    command = [
        sys.executable,
        "-m",
        "codebase_atlas",
        "git-ownership",
        str(repository),
        *arguments,
    ]
    environment = os.environ.copy()
    python_paths = [str(REPOSITORY / "src")]
    if environment.get("PYTHONPATH"):
        python_paths.append(environment["PYTHONPATH"])
    environment["PYTHONPATH"] = os.pathsep.join(python_paths)
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=environment,
        timeout=60,
    )
    if result.returncode:
        raise AssertionError(
            f"CLI 命令失败（{result.returncode}）：{command!r}\n"
            f"标准输出：\n{result.stdout}\n标准错误：\n{result.stderr}"
        )
    return result.stdout


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-directory-contributors-") as temp:
        temporary_root = Path(temp).resolve()
        repository = temporary_root / "project"
        repository.mkdir()
        _git(repository, "init", "--quiet", "--template=")

        _write(repository, "src/payments/core/tax.py", "RATE = 0.10\n")
        _commit(repository, "新增税率计算", "林青", "2024-01-05T09:00:00+00:00")
        _write(repository, "src/payments/core/tax.py", "RATE = 0.12\n")
        _commit(repository, "调整税率规则", "周宁", "2024-01-10T09:00:00+00:00")
        _write(repository, "src/payments/core/tax.py", "RATE = 0.08\n")
        _commit(repository, "再次调整税率", "林青", "2024-01-15T09:00:00+00:00")
        _write(repository, "src/payments/ui/form.py", "FORM = True\n")
        _commit(repository, "新增付款表单", "林青", "2024-01-18T09:00:00+00:00")
        _write(repository, "src/catalog/items.py", "ITEMS = []\n")
        _commit(repository, "新增商品目录", "陈宇", "2024-01-20T09:00:00+00:00")
        _write(repository, "src/payments-old/legacy.py", "LEGACY = True\n")
        _commit(repository, "新增旧版付款文件", "吴越", "2024-01-22T09:00:00+00:00")
        _write(repository, "src/payments/core/tax.py", "RATE = 0.06\n")
        _commit(repository, "后续税率调整", "后续提交作者", "2024-02-05T09:00:00+00:00")
        _write(repository, "src/payments/core/tax.py", "RATE = 0.07\n")
        _commit(repository, "旧版税率记录", "旧提交作者", "2023-12-31T09:00:00+00:00")

        report_path = temporary_root / "reports" / "payments.html"
        output = _run_cli(
            repository,
            "--since",
            "2024-01-01",
            "--until",
            "2024-01-31",
            "--directory",
            "src/payments",
            "--html",
            str(report_path),
        )
        assert "统计目录：src/payments（含子目录）" in output, output
        assert "提交：4 次，目录：2 个" in output, output
        assert "src/catalog" not in output and "src/payments-old" not in output
        assert "旧提交作者" not in output and "后续提交作者" not in output
        core_report = output.split("src/payments/core：", 1)[1].split("\n\n", 1)[0]
        assert core_report.index("林青：2 次") < core_report.index("周宁：1 次")
        assert report_path.is_file()
        report_html = report_path.read_text(encoding="utf-8")
        assert "src/payments/core" in report_html and "src/payments/ui" in report_html
        assert (
            "src/catalog" not in report_html and "src/payments-old" not in report_html
        )
        assert "旧提交作者" not in report_html and "后续提交作者" not in report_html
        core_html = report_html.split('data-module="src/payments/core">', 1)[1].split(
            "</section>", 1
        )[0]
        assert core_html.index("<tr><td>林青</td><td>2</td>") < core_html.index(
            "<tr><td>周宁</td><td>1</td>"
        )

        for directory, since, until, filename in (
            ("src/docs", "2024-01-01", "2024-01-31", "empty.html"),
            ("src/payments", "2024-01-23", "2024-01-31", "empty-window.html"),
        ):
            empty_report_path = report_path.parent / filename
            empty_output = _run_cli(
                repository,
                "--since",
                since,
                "--until",
                until,
                "--directory",
                directory,
                "--html",
                str(empty_report_path),
            )
            empty_message = (
                f"目录“{directory}（含子目录）”在指定时间范围内没有提交记录。"
            )
            assert "提交：0 次，目录：0 个" in empty_output, empty_output
            assert empty_message in empty_output, empty_output
            empty_html = empty_report_path.read_text(encoding="utf-8")
            assert f'<p class="empty">{empty_message}</p>' in empty_html
            assert 'data-module="' not in empty_html

    print(
        "目录贡献者冒烟验证通过：真实 Git 提交、日期与目录筛选、贡献者排行及无提交提示均符合预期。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
