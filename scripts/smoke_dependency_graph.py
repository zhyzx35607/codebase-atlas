"""在临时 Git 仓库中验证依赖图网页导出。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _run(command: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=cwd,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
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


def _create_repository(project: Path) -> None:
    package = project / "storefront"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "api.py").write_text(
        "from storefront.catalog import get_product\n"
        "from storefront.pricing import quote\n"
        "\n"
        "def product(product_id):\n"
        "    return get_product(product_id), quote(product_id)\n",
        encoding="utf-8",
    )
    (package / "catalog.py").write_text(
        "def get_product(product_id):\n    return product_id\n", encoding="utf-8"
    )
    (package / "pricing.py").write_text(
        "def quote(product_id):\n    return product_id\n", encoding="utf-8"
    )
    _run(["git", "init", "--quiet"], cwd=project)
    _run(["git", "config", "user.name", "Atlas Smoke Test"], cwd=project)
    _run(["git", "config", "user.email", "atlas-smoke@example.invalid"], cwd=project)
    _run(["git", "add", "."], cwd=project)
    _run(["git", "commit", "--quiet", "-m", "初始化依赖图冒烟仓库"], cwd=project)


def _assert_dependency_html(html_path: Path) -> None:
    html = html_path.read_text(encoding="utf-8")
    data_marker = '<script id="diagram-data" type="application/json">'
    if data_marker not in html:
        raise AssertionError("网页缺少内嵌图数据")
    serialized_graph = html.split(data_marker, 1)[1].split("</script>", 1)[0]
    graph = json.loads(serialized_graph)
    module_ids = {node["id"] for node in graph["nodes"]}
    expected_modules = {"storefront.api", "storefront.catalog", "storefront.pricing"}
    if not expected_modules <= module_ids:
        raise AssertionError(f"网页缺少预期模块：{expected_modules - module_ids}")

    edges = {(edge["source"], edge["target"]): edge for edge in graph["edges"]}
    for dependency in ("storefront.catalog", "storefront.pricing"):
        edge = edges.get(("storefront.api", dependency))
        if edge is None or "import" not in edge["kinds"]:
            raise AssertionError(f"网页缺少 api 到 {dependency} 的导入依赖")
        if f'data-source="storefront.api" data-target="{dependency}"' not in html:
            raise AssertionError(f"网页图形缺少 api 到 {dependency} 的有向边")

    for element in (
        'id="diagram"',
        'data-node="storefront.api"',
        'id="source-panel"',
        'id="source-title"',
        'id="source-link"',
        'id="source-code"',
        'id="dependencies"',
        "选择节点",
    ):
        if element not in html:
            raise AssertionError(f"网页缺少交互查看模块关系的元素：{element}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-dependency-graph-") as temporary:
        root = Path(temporary)
        project = root / "project"
        project.mkdir()
        _create_repository(project)

        html_path = root / "reports" / "dependency-map.html"
        command = [
            sys.executable,
            "-m",
            "atlas",
            "dependency-map",
            str(project),
            "--html",
            str(html_path),
        ]
        result = _run(command, cwd=REPOSITORY)
        if "已生成可点击的模块依赖图：" not in result.stdout:
            raise AssertionError(f"CLI 未确认网页生成：\n{result.stdout}")
        if not html_path.is_file():
            raise AssertionError(f"CLI 未生成网页文件：{html_path}")
        _assert_dependency_html(html_path)

    print("依赖图网页冒烟通过：真实 Git 仓库、CLI 导出、模块和有向依赖边均已核对。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
