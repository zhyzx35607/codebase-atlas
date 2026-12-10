from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def test_architecture_report_cli_creates_source_linked_stack_overview(
    tmp_path: Path,
) -> None:
    repository = Path(__file__).parents[1]
    project = tmp_path / "sample_service"
    package = project / "sample_service"
    package.mkdir(parents=True)
    (project / "pyproject.toml").write_text(
        '[project]\nname = "sample-service"\ndependencies = '
        '["fastapi>=0.100", "sqlalchemy>=2.0"]\n',
        encoding="utf-8",
    )
    (project / "package.json").write_text(
        '{"dependencies": {"@nestjs/core": "^10.0.0"}}', encoding="utf-8"
    )
    main_file = project / "main.py"
    main_file.write_text(
        "from fastapi import FastAPI\n"
        "from sample_service.catalog import get_item\n"
        "\n"
        "app = FastAPI()\n"
        "\n"
        "@app.get('/items/{item_id}')\n"
        "def item(item_id: str):\n"
        "    return get_item(item_id)\n",
        encoding="utf-8",
    )
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "catalog.py").write_text(
        "def get_item(item_id: str) -> dict[str, str]:\n"
        "    return {'id': item_id}\n",
        encoding="utf-8",
    )
    (project / "app.py").write_text(
        "from sample_service.catalog import get_item\n",
        encoding="utf-8",
    )
    html_path = tmp_path / "reports" / "architecture.html"

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "atlas",
            "architecture-report",
            str(project),
            "--html",
            str(html_path),
        ],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    )

    assert "已生成项目技术栈概览：" in result.stdout
    html = html_path.read_text(encoding="utf-8")
    assert "主要语言" in html and "Python" in html
    assert "FastAPI" in html
    assert "NestJS" in html
    assert "SQLAlchemy" in html
    assert "依赖清单" in html
    assert "main.py" in html and "catalog.py" in html
    assert f'href="{main_file.resolve().as_uri()}#L1"' in html
    assert f'href="{(package / "catalog.py").resolve().as_uri()}#L1"' in html
    assert "2 个关键文件" in result.stdout
