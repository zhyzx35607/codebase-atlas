"""通过真实 Atlas CLI 验证大文件与代码行数报告。"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

REPOSITORY = Path(__file__).resolve().parents[1]


class _ReportParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[dict[str, object]] = []
        self._row: dict[str, object] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "tr" and "data-path" in attributes:
            self._row = {
                "path": attributes["data-path"],
                "cells": [],
                "hrefs": [],
            }
        elif self._row is not None and tag == "td":
            self._cell = []
        elif self._row is not None and tag == "a" and attributes.get("href"):
            self._row["hrefs"].append(attributes["href"])

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "td" and self._row is not None and self._cell is not None:
            self._row["cells"].append("".join(self._cell).strip())
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    return result.stdout.strip()


def _run_cli(project: Path, *arguments: str) -> str:
    command = [sys.executable, "-m", "atlas", "large-files", str(project), *arguments]
    environment = os.environ.copy()
    python_paths = [str(REPOSITORY), str(REPOSITORY / "src")]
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


def _check_report(
    report_path: Path,
    project: Path,
    *,
    expected_paths: list[str],
    sort_label: str,
    expected_metrics: dict[str, tuple[int, int]],
    total_files: int,
    limit: int,
) -> None:
    content = report_path.read_text(encoding="utf-8")
    parser = _ReportParser()
    parser.feed(content)
    assert [row["path"] for row in parser.rows] == expected_paths, (
        f"{report_path} 的排序或数量上限不正确：{parser.rows!r}"
    )
    assert f"当前按{sort_label}降序排列" in content
    assert (
        f"显示 {len(expected_paths)} / {total_files} 个源文件（上限 {limit}）"
        in content
    )

    for row in parser.rows:
        path = str(row["path"])
        cells = row["cells"]
        size_bytes, lines = expected_metrics[path]
        assert cells == [path, f"{size_bytes:,} B", f"{lines:,}"], (
            f"{path} 的指标不正确：{cells!r}"
        )
        hrefs = row["hrefs"]
        assert len(hrefs) == 1 and hrefs[0].endswith("#L1"), (
            f"{path} 缺少源码相对链接：{hrefs!r}"
        )
        assert not Path(hrefs[0].partition("#")[0]).is_absolute()
        linked_source = (
            report_path.parent / unquote(hrefs[0].partition("#")[0])
        ).resolve()
        assert linked_source == (project / path).resolve(), (
            f"{path} 的相对源码链接无法解析：{hrefs[0]} -> {linked_source}"
        )


def main() -> int:
    with tempfile.TemporaryDirectory(
        prefix="atlas-large-file-", dir=os.environ.get("TMPDIR")
    ) as temporary:
        temporary_root = Path(temporary).resolve()
        project = temporary_root / "sample-project"
        source_root = project / "src"
        source_root.mkdir(parents=True)
        sources = {
            "src/size_leader.py": "# " + "x" * 300 + "\nvalue = 1\n",
            "src/line_leader.py": "value = 1\n" * 8,
            "src/mid.py": "value = 1\n" * 4,
        }
        for relative_path, contents in sources.items():
            (project / relative_path).write_text(contents, encoding="utf-8")

        _git(project, "init", "--quiet", "--template=")
        _git(project, "config", "user.name", "Atlas Smoke")
        _git(project, "config", "user.email", "atlas-smoke@example.invalid")
        _git(project, "config", "commit.gpgsign", "false")
        _git(project, "add", "--all")
        _git(project, "commit", "--quiet", "-m", "创建大文件报告冒烟仓库")

        expected_metrics = {
            path: (len(contents.encode("utf-8")), len(contents.splitlines()))
            for path, contents in sources.items()
        }
        size_report = temporary_root / "reports" / "by-size.html"
        size_output = _run_cli(
            project,
            "--sort",
            "size",
            "--limit",
            "2",
            "--html",
            str(size_report),
        )
        assert "按文件大小降序，显示 2 / 3 个文件" in size_output, size_output
        _check_report(
            size_report,
            project,
            expected_paths=["src/size_leader.py", "src/line_leader.py"],
            sort_label="文件大小",
            expected_metrics=expected_metrics,
            total_files=3,
            limit=2,
        )

        lines_output = _run_cli(project, "--sort", "lines", "--limit", "2")
        lines_report = project / ".atlas" / "large-files.html"
        assert "按源码行数降序，显示 2 / 3 个文件" in lines_output, lines_output
        _check_report(
            lines_report,
            project,
            expected_paths=["src/line_leader.py", "src/mid.py"],
            sort_label="源码行数",
            expected_metrics=expected_metrics,
            total_files=3,
            limit=2,
        )

    print(
        "大文件报告冒烟验证通过：真实 Git 仓库、两种排序、数量限制、指标及源码链接均已核对。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
