"""通过真实 Atlas CLI 和 Git 验证文件变更频率报告。"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
CHURN_PATHS = ("src/hot.py", "src/warm.py", "src/cold.py", "src/late.py")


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


def _commit(repository: Path, message: str) -> str:
    _git(repository, "add", "--all")
    _git(repository, "commit", "--quiet", "-m", message)
    return _git(repository, "rev-parse", "HEAD")


def _write(repository: Path, path: str, revision: int) -> None:
    target = repository / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f"REVISION = {revision}\n", encoding="utf-8")


def _run_cli(repository: Path, *arguments: str) -> str:
    command = [
        sys.executable,
        "-m",
        "codebase_atlas",
        "churn",
        "--repo",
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
            f"CLI command failed ({result.returncode}): {command!r}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result.stdout


def _table_rows(markdown: str) -> list[tuple[list[str], list[str]]]:
    parsed_rows: list[tuple[list[str], list[str]]] = []
    for line in markdown.splitlines():
        if "|" not in line:
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 2 or all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
            continue
        normalized = [cell.strip("`* ") for cell in cells]
        parsed_rows.append((cells, normalized))
    return parsed_rows


def _check_report(markdown: str) -> None:
    rows = _table_rows(markdown)
    expected_counts = {
        "src/hot.py": 3,
        "src/warm.py": 2,
    }
    found_paths: list[str] = []
    for cells, normalized_cells in rows:
        path = next(
            (candidate for candidate in CHURN_PATHS if candidate in normalized_cells),
            None,
        )
        if path is None:
            continue
        found_paths.append(path)
        if path in expected_counts:
            count_index = None
            for header_cells, normalized_headers in rows:
                path_index = next(
                    (
                        index
                        for index, header in enumerate(normalized_headers)
                        if any(
                            word in header.lower() for word in ("path", "路径", "文件")
                        )
                    ),
                    None,
                )
                if path_index is None or path_index >= len(header_cells):
                    continue
                count_index = next(
                    (
                        index
                        for index, header in enumerate(normalized_headers)
                        if any(
                            word in header.lower()
                            for word in ("commit", "提交", "次数", "count", "frequency")
                        )
                    ),
                    None,
                )
                if count_index is not None and count_index < len(cells):
                    break
                count_index = None

            if count_index is not None:
                count_cell = cells[count_index]
            else:
                numeric_cells = [
                    cell for cell in cells if re.fullmatch(r"[`* ]*\d+[`* ]*", cell)
                ]
                count_cell = numeric_cells[-1] if numeric_cells else ""
            actual_counts = re.findall(r"(?<!\d)\d+(?!\d)", count_cell)
            assert str(expected_counts[path]) in actual_counts, (
                f"{path} should have {expected_counts[path]} changed commits, "
                f"found row {cells!r}:\n{markdown}"
            )

    assert found_paths == ["src/hot.py", "src/warm.py"], (
        "--limit 2 should list hot.py then warm.py, excluding lower-frequency "
        f"and out-of-range files; found {found_paths!r}:\n{markdown}"
    )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-file-churn-") as temporary:
        temporary_root = Path(temporary).resolve()
        repository = temporary_root / "sample-project"
        repository.mkdir()
        _git(repository, "init", "--quiet", "--template=")
        _git(repository, "config", "user.name", "Atlas Smoke")
        _git(repository, "config", "user.email", "atlas-smoke@example.invalid")
        _git(repository, "config", "commit.gpgsign", "false")

        for path in CHURN_PATHS:
            _write(repository, path, 0)
        base_revision = _commit(repository, "创建基线文件")

        for path in ("src/hot.py", "src/warm.py", "src/cold.py"):
            _write(repository, path, 1)
        _commit(repository, "修改热点、温和和冷门文件")

        for path in ("src/hot.py", "src/warm.py"):
            _write(repository, path, 2)
        _commit(repository, "再次修改热点和温和文件")

        _write(repository, "src/hot.py", 3)
        range_end = _commit(repository, "再次修改热点文件")

        _write(repository, "src/late.py", 1)
        _commit(repository, "修改选定范围之外的文件")

        output = temporary_root / "reports" / "file-churn.md"
        _run_cli(
            repository,
            "--range",
            f"{base_revision}..{range_end}",
            "--limit",
            "2",
            "--output",
            str(output),
        )
        assert output.is_file(), f"CLI did not write Markdown output: {output}"
        _check_report(output.read_text(encoding="utf-8"))
        date_output = _run_cli(
            repository,
            "--since",
            "2000-01-01",
            "--until",
            "2099-12-31",
            "--limit",
            "2",
        )
        assert "src/hot.py：4 次变更" in date_output, date_output
        assert "src/warm.py：3 次变更" in date_output, date_output

    print(
        "文件变更频率冒烟验证通过：已检查真实提交频次、范围筛选、排名、"
        "数量限制、日期查询和 Markdown 导出。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
