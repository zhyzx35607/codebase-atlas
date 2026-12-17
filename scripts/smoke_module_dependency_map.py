"""在临时 Git 仓库中通过真实 CLI 验证模块依赖图导出。"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
EXPECTED_COUNTS = {
    "app": (0, 0),
    "app.pricing": (0, 1),
    "app.start": (2, 0),
    "app.storage": (0, 1),
    "app.store": (1, 1),
    "app.unrelated": (0, 0),
}
EXPECTED_EDGES = [
    ("app.start", "app.pricing"),
    ("app.start", "app.store"),
    ("app.store", "app.storage"),
]


def _environment(root: Path) -> dict[str, str]:
    environment = {
        name: value for name, value in os.environ.items() if not name.startswith("GIT_")
    }
    environment.update(
        {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CEILING_DIRECTORIES": str(root),
            "PYTHONPATH": str(REPOSITORY),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONIOENCODING": "utf-8",
            "TMPDIR": str(root),
            "XDG_CACHE_HOME": str(root / "cache"),
        }
    )
    return environment


def _run(
    command: list[str],
    cwd: Path,
    environment: dict[str, str],
    *,
    expect_success: bool = True,
) -> subprocess.CompletedProcess[str]:
    rendered = shlex.join(command)
    print(f"$ {rendered}", flush=True)
    result = subprocess.run(
        command,
        cwd=cwd,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    if (result.returncode == 0) != expect_success:
        raise RuntimeError(
            f"命令退出状态异常（{result.returncode}）\n{rendered}\n"
            f"stdout\n{result.stdout}\nstderr\n{result.stderr}"
        )
    return result


def _create_repository(project: Path, environment: dict[str, str]) -> None:
    package = project / "app"
    package.mkdir(parents=True)
    modules = {
        "__init__.py": "",
        "start.py": (
            "from pathlib import Path\n"
            "from app.pricing import quote\n"
            "from app.store import load\n"
            "\ndef run():\n    return quote(load(Path('item')))\n"
        ),
        "store.py": (
            "from app.storage import read\n\ndef load(path):\n    return read(path)\n"
        ),
        "pricing.py": "def quote(item):\n    return item\n",
        "storage.py": "def read(path):\n    return path.name\n",
        "unrelated.py": "def helper():\n    return None\n",
    }
    for filename, source in modules.items():
        (package / filename).write_text(source, encoding="utf-8")

    _run(["git", "init", "--quiet", "--template="], project, environment)
    _run(["git", "add", "--", "app"], project, environment)
    _run(
        [
            "git",
            "-c",
            "user.name=Atlas Smoke",
            "-c",
            "user.email=atlas-smoke@example.invalid",
            "commit",
            "--quiet",
            "-m",
            "添加模块依赖图冒烟样例",
        ],
        project,
        environment,
    )


def _assert_mermaid(diagram: str) -> None:
    if not diagram.startswith("flowchart LR\n"):
        raise AssertionError(f"Mermaid 输出缺少 flowchart LR 图头\n{diagram}")

    labels = {}
    arrows = []
    for raw_line in diagram.splitlines()[1:]:
        line = raw_line.strip()
        if node := re.fullmatch(r'(n\d+)\["([^"]+)"\]', line):
            node_id, label = node.groups()
            if node_id in labels:
                raise AssertionError(
                    f"Mermaid 中出现重复的节点编号 {node_id}\n{diagram}"
                )
            labels[node_id] = label
        elif arrow := re.fullmatch(r"(n\d+) --> (n\d+)", line):
            arrows.append(arrow.groups())
        elif line != "end" and not re.fullmatch(r'subgraph \w+\["[^"]+"\]', line):
            raise AssertionError(f"Mermaid 出现意外内容 {line!r}\n{diagram}")

    expected_labels = []
    for module, (outgoing, incoming) in EXPECTED_COUNTS.items():
        label = f"{module} · 直接依赖 {outgoing} · 被依赖 {incoming}"
        if outgoing == 0:
            label += " · 无已解析的项目内直接依赖"
        expected_labels.append(label)
    if sorted(labels.values()) != sorted(expected_labels):
        raise AssertionError(f"Mermaid 模块标签或依赖数量与预期不符\n{diagram}")

    modules = {node: label.split(" · ", 1)[0] for node, label in labels.items()}
    edges = sorted(
        (modules.get(source, source), modules.get(target, target))
        for source, target in arrows
    )
    if edges != EXPECTED_EDGES:
        raise AssertionError(
            f"Mermaid 有向边与预期不符\n预期 {EXPECTED_EDGES!r}\n实际 {edges!r}"
        )


def main() -> int:
    with tempfile.TemporaryDirectory(
        prefix="atlas-module-dependency-map-", dir=os.environ.get("TMPDIR") or None
    ) as temporary:
        root = Path(temporary).resolve()
        project = root / "project"
        environment = _environment(root)
        _create_repository(project, environment)

        cli = [sys.executable, "-m", "atlas"]
        dependency_map = [*cli, "dependency-map", str(project)]
        mermaid = [*dependency_map, "--format", "mermaid"]
        diagram = _run(mermaid, root, environment).stdout
        _assert_mermaid(diagram)
        print("[通过] Mermaid 含 6 个模块和 3 条直接依赖边，方向、去重和数量均正确。")

        output = root / "reports" / "dependency-map.mmd"
        written = _run([*mermaid, "--out", str(output)], root, environment)
        if "flowchart LR" in written.stdout:
            raise AssertionError("Mermaid --out 不应把图表正文写到标准输出")
        if "已生成模块依赖 Mermaid 图" not in written.stdout:
            raise AssertionError(f"Mermaid --out 未确认输出路径\n{written.stdout}")
        if not output.is_file() or output.read_text(encoding="utf-8") != diagram:
            raise AssertionError("Mermaid 导出文件应与标准输出一致")
        print("[通过] Mermaid 导出文件与标准输出一致。")

        empty_project = root / "empty-project"
        empty_project.mkdir()
        (empty_project / "README.md").write_text("# 仅含文档的项目\n", encoding="utf-8")
        empty = _run(
            [*cli, "dependency-map", str(empty_project), "--format", "mermaid"],
            root,
            environment,
        ).stdout
        if empty != 'flowchart LR\n  empty["未识别到可分析的 Python 或 Rust 模块"]\n':
            raise AssertionError(f"空图应包含无可分析模块的中文提示\n{empty}")
        print("[通过] 无直接依赖的模块及无可分析模块的项目均有中文提示。")

        missing = _run(
            [*cli, "module-deps", str(project), "app.strat"],
            root,
            environment,
            expect_success=False,
        )
        for message in ("未找到模块：app.strat", "候选 module id：", "app.start"):
            if message not in missing.stderr:
                raise AssertionError(
                    f"缺失模块提示应包含 {message!r}\n{missing.stderr}"
                )
        print("[通过] 查询不存在的模块返回错误并提示候选模块 app.start。")

        _run(dependency_map, root, environment)
        html_path = project / ".atlas" / "dependency-map.html"
        if not html_path.is_file():
            raise AssertionError("默认 HTML 导出应写入 .atlas/dependency-map.html")
        html = html_path.read_text(encoding="utf-8")
        marker = '<script id="diagram-data" type="application/json">'
        if marker not in html or "</script>" not in html:
            raise AssertionError("默认 HTML 缺少内嵌图数据")
        serialized = html.split(marker, 1)[1].split("</script>", 1)[0]
        html_graph = json.loads(serialized)
        html_modules = {node["id"] for node in html_graph.get("nodes", [])}
        if html_modules != set(EXPECTED_COUNTS):
            raise AssertionError(f"默认 HTML 模块集合不正确：{html_modules!r}")
        html_edges = sorted(
            (edge["source"], edge["target"]) for edge in html_graph.get("edges", [])
        )
        if html_edges != EXPECTED_EDGES:
            raise AssertionError(f"默认 HTML 依赖边不正确：{html_edges!r}")
        for element in (
            'id="source-link"',
            'data-node="app.start"',
            'data-source="app.start" data-target="app.store"',
        ):
            if element not in html:
                raise AssertionError(f"默认 HTML 导出缺少元素 {element!r}")
        print("[通过] 默认 HTML 包含模块、依赖边和源码链接。")

    print("模块依赖图冒烟通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
