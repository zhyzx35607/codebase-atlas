"""通过正式 Atlas CLI 冒烟检查 Python/Rust 符号影响报告。"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _cli_command() -> list[str]:
    if (REPOSITORY / "src" / "codebase_atlas" / "__main__.py").is_file():
        return [sys.executable, "-m", "codebase_atlas"]
    for executable in ("codebase-atlas", "atlas"):
        path = shutil.which(executable)
        if path:
            return [path]
    uv = shutil.which("uv")
    if uv:
        return [uv, "run", "atlas"]
    return [sys.executable, "-m", "atlas"]


def _environment() -> dict[str, str]:
    environment = os.environ.copy()
    source = str(REPOSITORY / "src")
    current = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = os.pathsep.join(
        item for item in (source, current) if item
    )
    return environment


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        env=_environment(),
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if result.returncode:
        raise RuntimeError(
            f"命令失败（{result.returncode}）：{' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _run_expected_error(command: list[str]) -> str:
    result = subprocess.run(
        command,
        cwd=REPOSITORY,
        env=_environment(),
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if result.returncode != 2:
        raise AssertionError(
            f"命令应以状态码 2 失败，实际为 {result.returncode}："
            f"{' '.join(command)}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result.stderr


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(relative)
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _assert_unchanged(project: Path, expected_hash: str) -> None:
    actual_hash = _tree_hash(project)
    if actual_hash != expected_hash:
        raise AssertionError(f"CLI 意外修改了项目源码树：{project}")


def _assert_contains(output: str, *expected: str) -> None:
    missing = [item for item in expected if item not in output]
    if missing:
        raise AssertionError(f"影响报告缺少 {missing!r}：\n{output}")


def _scan(project: Path, index: Path, source_hash: str) -> None:
    _run(_cli_command() + ["scan", str(project), "--out", str(index)])
    if not (index / "index.json").is_file():
        raise AssertionError(f"scan 没有生成索引：{index / 'index.json'}")
    _assert_unchanged(project, source_hash)


def _impact(
    project: Path,
    index: Path,
    symbol: str,
    source_hash: str,
    *,
    depth: int = 1,
    markdown: Path | None = None,
    index_file: bool = False,
) -> str:
    command = _cli_command() + [
        "symbol-impact",
        str(project),
        "--atlas",
        str(index / "index.json" if index_file else index),
        "--symbol",
        symbol,
        "--depth",
        str(depth),
    ]
    if markdown is not None:
        command.extend(["--markdown", str(markdown)])
    output = _run(command).stdout
    _assert_unchanged(project, source_hash)
    return output


def _write_python_fixture(project: Path) -> Path:
    source = project / "应用" / "计算.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "def legacy_total(value):\n"
        "    return value + 1\n"
        "\n"
        "def direct_caller(value):\n"
        "    return legacy_total(value)\n"
        "\n"
        "def top_caller(value):\n"
        "    return direct_caller(value)\n"
        "\n"
        "def isolated_symbol(value):\n"
        "    return value\n"
        "\n"
        "def unresolved_caller(value):\n"
        "    return external_service(value)\n"
        "\n"
        "def duplicate_symbol():\n"
        "    return None\n",
        encoding="utf-8",
    )
    (source.parent / "重复.py").write_text(
        "def duplicate_symbol():\n    return None\n",
        encoding="utf-8",
    )
    return source


def _write_rust_fixture(project: Path) -> None:
    source = project / "src" / "lib.rs"
    source.parent.mkdir(parents=True)
    source.write_text(
        "pub fn rust_target(value: i32) -> i32 {\n"
        "    value + 1\n"
        "}\n"
        "\n"
        "pub fn rust_caller(value: i32) -> i32 {\n"
        "    rust_target(value)\n"
        "}\n"
        "\n"
        "pub fn rust_isolated(value: i32) -> i32 {\n"
        "    value\n"
        "}\n",
        encoding="utf-8",
    )


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-symbol-impact-", dir=temporary_root
    ) as temporary:
        temporary_path = Path(temporary)

        python_project = temporary_path / "python_project"
        python_project.mkdir()
        python_source = _write_python_fixture(python_project)
        python_index = temporary_path / "python-index"
        python_markdown = temporary_path / "reports" / "python-impact.md"

        source_hash = _tree_hash(python_project)
        _scan(python_project, python_index, source_hash)
        missing = _run_expected_error(
            _cli_command()
            + [
                "symbol-impact",
                str(python_project),
                "--atlas",
                str(python_index),
                "--symbol",
                "missing_symbol",
            ]
        )
        _assert_contains(missing, "未找到符号：missing_symbol")
        _assert_unchanged(python_project, source_hash)
        ambiguous = _run_expected_error(
            _cli_command()
            + [
                "symbol-impact",
                str(python_project),
                "--atlas",
                str(python_index),
                "--symbol",
                "duplicate_symbol",
            ]
        )
        _assert_contains(
            ambiguous,
            "有歧义",
            "请使用限定名",
            "应用.计算.duplicate_symbol",
            "应用.重复.duplicate_symbol",
        )
        _assert_unchanged(python_project, source_hash)

        initial = _impact(
            python_project,
            python_index,
            "应用.计算.legacy_total",
            source_hash,
            depth=2,
            markdown=python_markdown,
        )
        _assert_contains(
            initial,
            "符号影响报告：应用.计算.legacy_total",
            "目标位置：应用/计算.py:1",
            "调用者：",
            "应用.计算.direct_caller（应用/计算.py:5",
            "应用.计算.top_caller（应用/计算.py:8",
        )
        markdown = python_markdown.read_text(encoding="utf-8")
        _assert_contains(
            markdown,
            "# 符号影响报告：`legacy_total`",
            "应用/计算.py:5",
            "应用.计算.direct_caller",
            "应用.计算.top_caller` — [`应用/计算.py:8",
            "关系类型：`call`",
        )

        unresolved_markdown = temporary_path / "reports" / "unresolved-impact.md"
        unresolved = _impact(
            python_project,
            python_index,
            "应用.计算.unresolved_caller",
            source_hash,
            markdown=unresolved_markdown,
        )
        _assert_contains(unresolved, "external_service", "置信度：unresolved")
        _assert_contains(
            unresolved_markdown.read_text(encoding="utf-8"),
            "external_service",
            "关系类型：`call`",
            "置信度：`unresolved`",
        )

        python_source.write_text(
            python_source.read_text(encoding="utf-8")
            + "\ndef added_caller(value):\n"
            + "    return legacy_total(value)\n",
            encoding="utf-8",
        )
        source_hash = _tree_hash(python_project)
        _scan(python_project, python_index, source_hash)
        added = _impact(
            python_project,
            python_index,
            "legacy_total",
            source_hash,
            index_file=True,
        )
        _assert_contains(
            added,
            "调用者：",
            "应用.计算.added_caller（应用/计算.py:20",
        )

        python_source.write_text(
            python_source.read_text(encoding="utf-8").replace(
                "legacy_total", "renamed_total"
            ),
            encoding="utf-8",
        )
        source_hash = _tree_hash(python_project)
        _scan(python_project, python_index, source_hash)
        renamed = _impact(
            python_project,
            python_index,
            "应用.计算.renamed_total",
            source_hash,
        )
        _assert_contains(
            renamed,
            "符号影响报告：应用.计算.renamed_total",
            "应用.计算.direct_caller",
            "应用.计算.added_caller",
        )
        if "legacy_total" in renamed:
            raise AssertionError(f"重命名后的报告仍包含旧符号名：\n{renamed}")

        isolated = _impact(
            python_project,
            python_index,
            "应用.计算.isolated_symbol",
            source_hash,
        )
        _assert_contains(
            isolated,
            "符号影响报告：应用.计算.isolated_symbol",
            "调用者：\n  无。",
            "被调用者：\n  无。",
            "受影响位置：\n  无。",
        )

        rust_project = temporary_path / "rust_project"
        rust_project.mkdir()
        _write_rust_fixture(rust_project)
        rust_index = temporary_path / "rust-index"
        source_hash = _tree_hash(rust_project)
        _scan(rust_project, rust_index, source_hash)
        rust_report = _impact(
            rust_project,
            rust_index,
            "rust_target",
            source_hash,
            index_file=True,
        )
        _assert_contains(
            rust_report,
            "符号影响报告：rust_project.rust_target",
            "目标位置：src/lib.rs:1",
            "rust_project.rust_caller（src/lib.rs:6",
        )
        rust_isolated = _impact(rust_project, rust_index, "rust_isolated", source_hash)
        _assert_contains(
            rust_isolated,
            "调用者：\n  无。",
            "被调用者：\n  无。",
            "受影响位置：\n  无。",
        )

    print(
        "符号影响报告冒烟通过：已核对 Python/Rust 调用、新增与重命名符号、"
        "无引用及无匹配/歧义提示、中文路径、终端/Markdown 输出及源码树只读性。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
