from __future__ import annotations

import json
from pathlib import Path

import pytest

from codebase_atlas.cli import _render_symbol_search_result, main


@pytest.fixture
def search_atlas(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    project = tmp_path / "sample_project"
    project.mkdir()
    (project / "catalog.py").write_text(
        "raise RuntimeError('scanned source must not execute')\n"
        "\n"
        "@staticmethod\n"
        "def lookup_product(sku: str) -> str:\n"
        "    return f'商品：{sku}'\n"
        "\n"
        "\n"
        "class ProductCatalog:\n"
        "    def title(self) -> str:\n"
        "        return '商品目录'\n",
        encoding="utf-8",
    )
    output = tmp_path / "atlas"
    assert main(["scan", str(project), "--out", str(output)]) == 0
    capsys.readouterr()
    return output


@pytest.mark.parametrize("index_file", [False, True])
@pytest.mark.parametrize(
    ("query", "kind", "header", "definition", "body"),
    [
        (
            "lookup_prod",
            "function",
            "函数  lookup_product  catalog.py:4",
            "4 | def lookup_product(sku: str) -> str:",
            "5 |     return f'商品：{sku}'",
        ),
        (
            "lookup_prod",
            "函数",
            "函数  lookup_product  catalog.py:4",
            "4 | def lookup_product(sku: str) -> str:",
            "5 |     return f'商品：{sku}'",
        ),
        (
            "ProdCat",
            "class",
            "类  ProductCatalog  catalog.py:8",
            "8 | class ProductCatalog:",
            "10 |         return '商品目录'",
        ),
        (
            "title",
            "method",
            "方法  ProductCatalog.title  catalog.py:9",
            "9 |     def title(self) -> str:",
            "10 |         return '商品目录'",
        ),
    ],
)
def test_search_cli_shows_numbered_source_from_index(
    search_atlas: Path,
    capsys: pytest.CaptureFixture[str],
    index_file: bool,
    query: str,
    kind: str,
    header: str,
    definition: str,
    body: str,
) -> None:
    index = search_atlas / "index.json" if index_file else search_atlas
    assert main(["search", query, "--atlas", str(index), "--kind", kind]) == 0
    output = capsys.readouterr().out
    assert header in output
    assert definition in output
    assert body in output


def test_search_cli_json_stdout_has_schema_and_data(
    search_atlas: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(
            [
                "search",
                "lookup_prod",
                "--atlas",
                str(search_atlas),
                "--kind",
                "function",
                "--format",
                "json",
            ]
        )
        == 0
    )

    output = json.loads(capsys.readouterr().out)
    assert output["schema"] == "codebase-atlas.symbol-search.v1"
    assert output["data"]["query"] == "lookup_prod"
    assert output["data"]["kind"] == "function"
    result = output["data"]["results"][0]
    assert set(result) == {
        "id",
        "name",
        "qualname",
        "kind",
        "type",
        "path",
        "line",
        "source",
        "score",
    }
    assert result["qualname"] == "lookup_product"


def test_search_cli_json_output_file_preserves_query_location_and_source(
    search_atlas: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output_path = tmp_path / "search.json"
    assert (
        main(
            [
                "search",
                "lookup_prod",
                "--atlas",
                str(search_atlas),
                "--kind",
                "function",
                "--format",
                "json",
                "--output",
                str(output_path),
            ]
        )
        == 0
    )

    capsys.readouterr()
    output = json.loads(output_path.read_text(encoding="utf-8"))
    assert output["schema"] == "codebase-atlas.symbol-search.v1"
    assert output["data"]["query"] == "lookup_prod"
    result = output["data"]["results"][0]
    assert result["path"] == "catalog.py"
    assert result["line"] == 4
    assert "def lookup_product(sku: str) -> str:" in result["source"]


def test_search_cli_json_empty_results_keep_the_versioned_shape(
    search_atlas: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(
            [
                "search",
                "zzzzzz",
                "--atlas",
                str(search_atlas),
                "--format",
                "json",
            ]
        )
        == 0
    )

    output = json.loads(capsys.readouterr().out)
    assert output == {
        "schema": "codebase-atlas.symbol-search.v1",
        "data": {"query": "zzzzzz", "kind": None, "results": []},
    }


def test_search_cli_help_describes_source_in_chinese(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as result:
        main(["search", "--help"])
    assert result.value.code == 0
    output = capsys.readouterr().out
    assert "用法：" in output
    assert "位置参数：" in output
    assert "选项：" in output
    assert "路径、行号及源码片段" in output
    assert "--atlas" in output and "--kind" in output and "--limit" in output
    assert "--format" in output and "--output" in output
    assert "usage:" not in output and "options:" not in output


def test_search_cli_empty_result_is_friendly_and_successful(
    search_atlas: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["search", "zzzzzz", "--atlas", str(search_atlas)]) == 0
    output = capsys.readouterr()
    assert output.out == "没有找到与“zzzzzz”匹配的符号或文件。\n"
    assert output.err == ""


def test_search_source_excerpt_is_bounded_and_preserves_line_numbers() -> None:
    result = {
        "type": "函数",
        "qualname": "long_function",
        "path": "catalog.py",
        "line": 40,
        "source": "\n".join(f"    value_{number} = {number}" for number in range(15)),
    }
    output = _render_symbol_search_result(result)
    assert "catalog.py:40" in output
    assert "40 |     value_0 = 0" in output
    assert "51 |     value_11 = 11" in output
    assert "value_12" not in output
    assert "源码片段已截断" in output


def test_search_missing_source_still_shows_its_location() -> None:
    output = _render_symbol_search_result(
        {"type": "文件", "qualname": "catalog", "path": "catalog.py", "line": 1}
    )
    assert "文件  catalog  catalog.py:1" in output
    assert "索引未包含可显示的源码片段" in output
