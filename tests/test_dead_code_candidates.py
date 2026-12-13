from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest

from atlas.dead_code_candidates import analyze
from codebase_atlas.entrypoint import main

PROJECT = (
    Path(__file__).resolve().parents[1]
    / "examples"
    / "dead_code_candidates"
    / "project"
)


def test_cli_exports_unreferenced_and_public_entrypoint_candidates(
    tmp_path: Path, capsys
) -> None:
    html_path = tmp_path / "review.html"
    csv_path = tmp_path / "review.csv"

    status = main(
        [
            "dead-code-candidates",
            str(PROJECT),
            "--html",
            str(html_path),
            "--csv",
            str(csv_path),
        ]
    )

    captured = capsys.readouterr()
    assert status == 0
    assert f"已生成 HTML 审阅清单：{html_path}" in captured.out
    assert f"已生成 CSV 候选清单：{csv_path}" in captured.out

    html_document = html_path.read_text(encoding="utf-8")
    orphan_uri = (PROJECT / "sample_service/orphan.py").resolve().as_uri() + "#L1"
    assert (
        f'<a class="export" href="{csv_path.as_posix()}">下载 CSV</a>'
        in html_document
    )
    assert '<a href="#source-0">sample_service/orphan.py:1</a>' in html_document
    assert 'class="source-line definition" id="source-0"' in html_document
    assert f'href="{orphan_uri}"' in html_document
    assert "未发现可解析的项目内直接调用者不代表函数可以删除" in html_document
    assert "plugin_hook" in html_document
    assert "__all__ 公开导出" in html_document

    assert csv_path.read_bytes().startswith(b"\xef\xbb\xbf")
    with csv_path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == [
            "symbol",
            "path",
            "line",
            "status",
            "review_flags",
            "qualname",
        ]
        rows = list(reader)

    assert {row["qualname"]: row for row in rows} == {
        "legacy_cache_key": {
            "symbol": "legacy_cache_key",
            "path": "sample_service/orphan.py",
            "line": "1",
            "status": "未发现调用者",
            "review_flags": "",
            "qualname": "legacy_cache_key",
        },
        "plugin_hook": {
            "symbol": "plugin_hook",
            "path": "sample_service/public_api.py",
            "line": "6",
            "status": "未发现调用者",
            "review_flags": "__all__ 公开导出",
            "qualname": "plugin_hook",
        },
        "PluginExtension.handle_event": {
            "symbol": "handle_event",
            "path": "sample_service/public_api.py",
            "line": "14",
            "status": "未发现调用者",
            "review_flags": "__all__ 公开导出",
            "qualname": "PluginExtension.handle_event",
        },
        "process_item": {
            "symbol": "process_item",
            "path": "sample_service/worker.py",
            "line": "9",
            "status": "未发现调用者",
            "review_flags": "",
            "qualname": "process_item",
        },
    }


def test_cli_refuses_to_overwrite_python_source(tmp_path: Path) -> None:
    source_path = PROJECT / "sample_service" / "orphan.py"
    original_source = source_path.read_text(encoding="utf-8")

    with pytest.raises(SystemExit) as result:
        main(
            [
                "dead-code-candidates",
                str(PROJECT),
                "--html",
                str(tmp_path / "review.html"),
                "--csv",
                str(source_path),
            ]
        )

    assert result.value.code == 2
    assert source_path.read_text(encoding="utf-8") == original_source


def test_constructed_class_methods_are_not_unreferenced_candidates(
    tmp_path: Path,
) -> None:
    (tmp_path / "models.py").write_text(
        "class Widget:\n"
        "    def __new__(cls):\n"
        "        return object.__new__(cls)\n"
        "\n"
        "    def __init__(self):\n"
        "        self.ready = True\n"
        "\n"
        "widget = Widget()\n",
        encoding="utf-8",
    )

    report = analyze(tmp_path)
    candidates = {item["qualname"] for item in report["candidates"]}

    assert "Widget.__new__" not in candidates
    assert "Widget.__init__" not in candidates


def test_function_local_import_is_not_marked_as_public_export(tmp_path: Path) -> None:
    (tmp_path / "public_api.py").write_text(
        "from public_impl import public_function as api\n"
        "__all__ = ['api', 'PublicClass']\n"
        "\n"
        "def load_optional_dependency():\n"
        "    from internal_impl import internal_function as api\n"
        "\n"
        "class PublicClass:\n"
        "    def method(self):\n"
        "        def nested_helper():\n"
        "            return None\n",
        encoding="utf-8",
    )
    (tmp_path / "public_impl.py").write_text(
        "def public_function():\n    return None\n",
        encoding="utf-8",
    )
    (tmp_path / "internal_impl.py").write_text(
        "def internal_function():\n    return None\n",
        encoding="utf-8",
    )

    report = analyze(tmp_path)
    candidates = {item["qualname"]: item for item in report["candidates"]}

    assert candidates["public_function"]["review_flags"] == ["__all__ 公开导出"]
    assert candidates["internal_function"]["review_flags"] == []
    assert candidates["PublicClass.method"]["review_flags"] == ["__all__ 公开导出"]
    assert candidates["PublicClass.method.nested_helper"]["review_flags"] == []


def test_route_handler_is_marked_as_review_candidate(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "from fastapi import FastAPI\n"
        "app = FastAPI()\n"
        "\n"
        "@app.get('/health')\n"
        "def health():\n"
        "    return {'ok': True}\n",
        encoding="utf-8",
    )

    report = analyze(tmp_path)

    assert report["candidates"] == [
        {
            "id": "app:health@5",
            "symbol": "health",
            "qualname": "health",
            "path": "app.py",
            "line": 5,
            "status": "未发现调用者",
            "review_flags": ["路由处理函数"],
            "routes": [{"methods": ["GET"], "path": "/health"}],
            "source_uri": f"{(tmp_path / 'app.py').resolve().as_uri()}#L5",
            "source_preview": [
                {"number": 3, "text": ""},
                {"number": 4, "text": "@app.get('/health')"},
                {"number": 5, "text": "def health():"},
                {"number": 6, "text": "    return {'ok': True}"},
            ],
        }
    ]
