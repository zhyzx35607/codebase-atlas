"""在临时 Git 仓库中通过真实 CLI 冒烟检查符号搜索。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

REPOSITORY = Path(__file__).resolve().parents[1]
TEXT_QUERY = "ATLAS_SEARCH_NEEDLE"


def _environment() -> dict[str, str]:
    environment = {
        name: value for name, value in os.environ.items() if not name.startswith("GIT_")
    }
    environment["GIT_CONFIG_GLOBAL"] = os.devnull
    environment["GIT_CONFIG_NOSYSTEM"] = "1"
    environment["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(REPOSITORY), environment.get("PYTHONPATH", "")) if part
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return environment


def _run_git(directory: Path, *arguments: str) -> None:
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Atlas Smoke",
            "-c",
            "user.email=atlas-smoke@example.invalid",
            "-c",
            "commit.gpgsign=false",
            *arguments,
        ],
        cwd=directory,
        env=_environment(),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )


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
    (project / "catalog.py").write_text(
        "class Catalog:\n"
        "    def __init__(self, items):\n"
        "        self.items = items\n"
        "\n"
        "def build_catalog(items):\n"
        "    return Catalog(items)\n",
        encoding="utf-8",
    )
    (project / "checkout.py").write_text(
        "from catalog import build_catalog\n"
        "\n"
        "def checkout(items):\n"
        "    return build_catalog(items)\n",
        encoding="utf-8",
    )
    (project / "catalog_primary.py").write_text(
        "def find_product(product_id):\n    return product_id\n",
        encoding="utf-8",
    )
    (project / "catalog_archive.py").write_text(
        "def find_product(product_id):\n    return None\n",
        encoding="utf-8",
    )
    notes = project / "text_samples" / "notes.py"
    notes.parent.mkdir()
    notes.write_text(
        "def load_note():\n"
        '    before = "before_context"\n'
        '    marker_one = "ATLAS_SEARCH_NEEDLE python first"\n'
        '    after = "after_context"\n'
        "    return marker_one\n"
        "\n"
        "def repeat_note():\n"
        '    marker_two = "ATLAS_SEARCH_NEEDLE python second"\n'
        "    return marker_two\n",
        encoding="utf-8",
    )
    rust = project / "rust" / "src" / "lib.rs"
    rust.parent.mkdir(parents=True)
    rust.write_text(
        "pub fn rust_note() -> &'static str {\n"
        '    let before = "before_context";\n'
        '    let marker = "ATLAS_SEARCH_NEEDLE rust first";\n'
        '    let after = "after_context";\n'
        "    marker\n"
        "}\n"
        "\n"
        "pub fn repeat_note() -> &'static str {\n"
        '    "ATLAS_SEARCH_NEEDLE rust second"\n'
        "}\n",
        encoding="utf-8",
    )


def _text_results(project: Path, atlas: Path, *arguments: str) -> list[dict[str, Any]]:
    result = _run_cli(
        project,
        "search",
        TEXT_QUERY,
        "--atlas",
        str(atlas),
        "--mode",
        "text",
        "--format",
        "json",
        *arguments,
    )
    report = json.loads(result.stdout)
    if report.get("schema") != "codebase-atlas.symbol-search.v1":
        raise AssertionError(f"搜索 JSON 缺少版本标识：\n{result.stdout}")
    if report["data"]["query"] != TEXT_QUERY:
        raise AssertionError(f"搜索 JSON 未保留查询词：\n{result.stdout}")
    return report["data"]["results"]


class _SearchPage(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.identifiers: set[str] = set()
        self.hrefs: list[str] = []

    def handle_starttag(
        self, tag: str, attributes: list[tuple[str, str | None]]
    ) -> None:
        values = dict(attributes)
        identifier = values.get("id")
        if identifier:
            if identifier in self.identifiers:
                raise AssertionError(f"HTML 包含重复锚点：{identifier}")
            self.identifiers.add(identifier)
        href = values.get("href")
        if href:
            self.hrefs.append(href)


def _assert_text_search(project: Path, atlas: Path) -> None:
    expected_locations = {
        ("text_samples/notes.py", 3),
        ("text_samples/notes.py", 8),
        ("rust/src/lib.rs", 3),
        ("rust/src/lib.rs", 9),
    }
    results = _text_results(project, atlas, "--context", "0")
    locations = [(result["path"], result["line"]) for result in results]
    if len(locations) != 4 or set(locations) != expected_locations:
        raise AssertionError(f"正文搜索未返回准确的 Python/Rust 位置：{results!r}")
    for result in results:
        if (
            len(result["source"].splitlines()) != 1
            or TEXT_QUERY not in result["source"]
        ):
            raise AssertionError(f"--context 0 应仅包含匹配行：{result!r}")

    for language in ("python", "py", "rust", "rs"):
        results = _text_results(
            project, atlas, "--language", language, "--context", "0"
        )
        expected_path = (
            "text_samples/notes.py"
            if language in {"python", "py"}
            else "rust/src/lib.rs"
        )
        expected = {
            location for location in expected_locations if location[0] == expected_path
        }
        actual = [(result["path"], result["line"]) for result in results]
        if len(actual) != 2 or set(actual) != expected:
            raise AssertionError(f"--language {language} 筛选结果错误：{results!r}")
    print("[通过] 正文搜索、Python/Rust 语言筛选及 py/rs 别名，路径和行号准确")

    results = _text_results(
        project,
        atlas,
        "--path",
        "text_samples/*.py",
        "--context",
        "1",
        "--limit",
        "1",
    )
    expected_source = [
        '    before = "before_context"',
        '    marker_one = "ATLAS_SEARCH_NEEDLE python first"',
        '    after = "after_context"',
    ]
    if len(results) != 1 or (results[0]["path"], results[0]["line"]) != (
        "text_samples/notes.py",
        3,
    ):
        raise AssertionError(f"--path 和 --limit 未返回唯一预期位置：{results!r}")
    if results[0]["source"].splitlines() != expected_source:
        raise AssertionError(f"--context 1 未保留准确的相邻三行：{results!r}")

    terminal = _run_cli(
        project,
        "search",
        TEXT_QUERY,
        "--atlas",
        str(atlas),
        "--mode",
        "text",
        "--path",
        "text_samples/notes.py",
        "--context",
        "1",
        "--limit",
        "1",
    ).stdout
    numbered_source = [line.strip() for line in terminal.splitlines() if " | " in line]
    expected_numbered = [
        f"{number} | {source}" for number, source in enumerate(expected_source, start=2)
    ]
    if (
        "text_samples/notes.py:3" not in terminal
        or numbered_source != expected_numbered
    ):
        raise AssertionError(f"正文终端片段的路径或真实行号不正确：\n{terminal}")
    print(
        "[通过] --path、--context 和 --limit：text_samples/notes.py:3，上下文第 2–4 行"
    )


def _assert_html_search(project: Path, atlas: Path) -> None:
    output = project.parent / "reports" / "search.html"
    _run_cli(
        project,
        "search",
        TEXT_QUERY,
        "--atlas",
        str(atlas),
        "--mode",
        "text",
        "--path",
        "text_samples/*.py",
        "--context",
        "1",
        "--limit",
        "2",
        "--format",
        "html",
        "--output",
        str(output),
    )
    rendered = output.read_text(encoding="utf-8")
    page = _SearchPage()
    page.feed(rendered)
    expected_anchors = {
        "result-1-L2",
        "result-1-L3",
        "result-1-L4",
        "result-2-L7",
        "result-2-L8",
        "result-2-L9",
    }
    actual_anchors = {
        identifier for identifier in page.identifiers if "-L" in identifier
    }
    if actual_anchors != expected_anchors:
        raise AssertionError(f"HTML 源码行锚点不准确：{actual_anchors!r}")
    for href in page.hrefs:
        if href.startswith("#") and href[1:] not in page.identifiers:
            raise AssertionError(f"HTML 存在无法跳转的锚点：{href}")
    for number, line in ((1, 3), (2, 8)):
        target = f"#result-{number}-L{line}"
        source_uri = (project / "text_samples" / "notes.py").as_uri() + f"#L{line}"
        if target not in page.hrefs or source_uri not in page.hrefs:
            raise AssertionError(f"HTML 缺少准确的结果或本机源码链接：{target}")
        if f"text_samples/notes.py:{line}" not in rendered:
            raise AssertionError(f"HTML 未显示正确的路径和行号：{line}")
    if TEXT_QUERY not in rendered:
        raise AssertionError("HTML 未嵌入可离线阅读的匹配源码")
    print("[通过] HTML 阅读页：text_samples/notes.py:3、:8，源码行锚点与本机链接可跳转")


def _assert_search_result(
    result: subprocess.CompletedProcess[str],
    kind: str,
    name: str,
    location: str,
    source: str,
) -> None:
    rows = [
        line.split()
        for line in result.stdout.splitlines()
        if line.split() and line.split()[0] in {"类", "函数", "方法", "文件"}
    ]
    if rows != [[kind, name, location]]:
        raise AssertionError(
            f"CLI 搜索应仅返回 {kind} {name} {location}：\n{result.stdout}"
        )
    if source not in result.stdout:
        raise AssertionError(f"CLI 搜索未显示源码片段 {source!r}：\n{result.stdout}")
    print(f"[通过] 类型筛选与定义定位：{kind} {name} {location}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-symbol-search-") as temporary:
        project = Path(temporary) / "project"
        project.mkdir()
        _run_git(project, "init", "--quiet", "--template=", "--initial-branch=main")
        _write_fixture(project)
        _run_git(project, "add", "--all")
        _run_git(project, "commit", "--quiet", "-m", "添加符号搜索冒烟样例")
        atlas = project / ".atlas"

        _run_cli(project, "scan", str(project), "--out", str(atlas))
        if not (atlas / "index.json").is_file():
            raise AssertionError("scan 没有生成 .atlas/index.json")
        print("[通过] 临时 Git 仓库已初始化并提交样例，scan 已生成 .atlas/index.json")

        function_search = _run_cli(
            project,
            "search",
            "bldctlg",
            "--atlas",
            str(atlas),
            "--kind",
            "function",
        )
        _assert_search_result(
            function_search,
            "函数",
            "build_catalog",
            "catalog.py:5",
            "def build_catalog(items):",
        )

        class_search = _run_cli(
            project,
            "search",
            "ctlg",
            "--atlas",
            str(atlas),
            "--kind",
            "class",
        )
        _assert_search_result(
            class_search, "类", "Catalog", "catalog.py:1", "class Catalog:"
        )

        symbol_calls = _run_cli(
            project,
            "symbol-query",
            "build_catalog",
            "--atlas",
            str(atlas),
            "--kind",
            "function",
            "--calls",
        )
        for expected in (
            "build_catalog",
            "checkout.py:4",
            "build_catalog(items)",
        ):
            if expected not in symbol_calls.stdout:
                raise AssertionError(
                    f"symbol-query --calls 未显示 {expected!r}：\n{symbol_calls.stdout}"
                )
        print("[通过] 调用位置：build_catalog(items) checkout.py:4")

        duplicate_search = _run_cli(
            project,
            "symbol-query",
            "find_product",
            "--atlas",
            str(atlas),
            "--kind",
            "function",
        )
        for expected in (
            "catalog_primary.find_product",
            "catalog_primary.py:1",
            "catalog_archive.find_product",
            "catalog_archive.py:1",
        ):
            if expected not in duplicate_search.stdout:
                raise AssertionError(
                    f"重复名称查询未显示限定名和位置 {expected!r}：\n"
                    f"{duplicate_search.stdout}"
                )
        print("[通过] 同名函数定位：catalog_primary.py:1、catalog_archive.py:1")

        missing_search = _run_cli(
            project,
            "search",
            "does_not_exist",
            "--atlas",
            str(atlas),
        )
        expected_hint = "没有找到与“does_not_exist”匹配的符号或文件。"
        if missing_search.stdout.strip() != expected_hint:
            raise AssertionError(f"CLI 没有给出无匹配提示：\n{missing_search.stdout}")
        print("[通过] 无匹配查询返回明确提示")

        _assert_text_search(project, atlas)
        _assert_html_search(project, atlas)

    print(
        "符号搜索冒烟通过：临时 Git 提交、真实 CLI、类型筛选、定义位置、重复名称、"
        "调用位置、无匹配提示、正文与语言筛选、上下文与数量限制、HTML 源码锚点。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
