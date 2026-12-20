"""通过已安装的 Atlas CLI 验证聚焦 Mermaid 图与 Markdown 导出。"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
MODULE_PATHS = {
    "app": "app/__init__.py",
    "app.center": "app/center.py",
    "app.branch": "app/branch.py",
    "app.middle": "app/middle.py",
    "app.leaf": "app/leaf.py",
    "app.cycle_a": "app/cycle_a.py",
    "app.cycle_b": "app/cycle_b.py",
    "app.isolated": "app/isolated.py",
    "app.one": "app/one/__init__.py",
    "app.one.common": "app/one/common.py",
    "app.two": "app/two/__init__.py",
    "app.two.common": "app/two/common.py",
}
NODE = re.compile(r'([A-Za-z_][A-Za-z_0-9]*)\["([^"\n]*)"\](?:::\w+)?;?')
SUBGRAPH = re.compile(r'subgraph\s+([A-Za-z_][A-Za-z_0-9]*)\["[^"\n]*"\];?')
EDGE = re.compile(
    r"([A-Za-z_][A-Za-z_0-9]*)\s+-->(?:\|[^|]*\|)?\s*"
    r"([A-Za-z_][A-Za-z_0-9]*);?"
)


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--atlas-executable",
        default=os.environ.get("ATLAS_EXECUTABLE"),
        help="已安装的 atlas 或 codebase-atlas 可执行文件（也可用 ATLAS_EXECUTABLE）",
    )
    parser.add_argument(
        "--artifacts",
        type=Path,
        default=os.environ.get("ATLAS_FOCUSED_ARTIFACTS"),
        help="保留 Markdown、Mermaid 和命令记录（也可用 ATLAS_FOCUSED_ARTIFACTS）",
    )
    return parser.parse_args()


def _executable(requested: str | None) -> str:
    candidates = [requested] if requested else ["atlas", "codebase-atlas"]
    for candidate in candidates:
        if candidate and (executable := shutil.which(os.path.expanduser(candidate))):
            return str(Path(executable).absolute())
    raise RuntimeError(
        "未找到已安装的 Atlas CLI。请先安装项目并把 atlas 加入 PATH，"
        "或通过 --atlas-executable / ATLAS_EXECUTABLE 指定可执行文件。"
        "本脚本不会使用 PYTHONPATH 或 python -m 临时入口。"
    )


def _environment(root: Path) -> dict[str, str]:
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("GIT_") and name not in {"PYTHONPATH", "PYTHONHOME"}
    }
    environment.update(
        {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CEILING_DIRECTORIES": str(root),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONIOENCODING": "utf-8",
            "TMPDIR": str(root),
        }
    )
    return environment


def _run(
    command: list[str],
    root: Path,
    environment: dict[str, str],
    transcript: list[str],
    *,
    expect_success: bool = True,
) -> subprocess.CompletedProcess[str]:
    rendered = shlex.join(command)
    print(f"$ {rendered}", flush=True)
    result = subprocess.run(
        command,
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=60,
    )
    transcript.append(
        f"$ {rendered}\n退出码：{result.returncode}\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}\n"
    )
    if (result.returncode == 0) != expect_success:
        raise AssertionError(f"命令退出状态不符合预期：\n{transcript[-1]}")
    return result


def _write_project(project: Path) -> None:
    sources = {
        "app/__init__.py": "",
        "app/center.py": (
            "import json\n"
            "from app.branch import run as branch_run\n"
            "from app.cycle_a import value as cycle_value\n"
            "from app.one.common import value as common_value\n\n"
            "def run():\n"
            "    return json.dumps([branch_run(), cycle_value(), common_value()])\n"
        ),
        "app/branch.py": (
            "from app.middle import run as middle_run\n\n"
            "def run():\n    return middle_run()\n"
        ),
        "app/middle.py": (
            "from app.leaf import value\n\ndef run():\n    return value()\n"
        ),
        "app/leaf.py": "def value():\n    return 'leaf'\n",
        "app/cycle_a.py": (
            "from app.cycle_b import value as other_value\n\n"
            "def value():\n    return other_value()\n"
        ),
        "app/cycle_b.py": (
            "from app.cycle_a import value as other_value\n\n"
            "def value():\n    return other_value()\n"
        ),
        "app/isolated.py": "def value():\n    return 'isolated'\n",
        "app/one/__init__.py": "",
        "app/one/common.py": "def value():\n    return 'one'\n",
        "app/two/__init__.py": "",
        "app/two/common.py": "def value():\n    return 'two'\n",
    }
    for relative, contents in sources.items():
        path = project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding="utf-8")


def _sources(project: Path) -> dict[str, bytes]:
    return {
        path.relative_to(project).as_posix(): path.read_bytes()
        for path in project.rglob("*.py")
    }


def _parse_report(
    markdown: str, expected_modules: set[str], expected_edges: set[tuple[str, str]]
) -> tuple[dict[str, str], str]:
    blocks = re.findall(
        r"^```mermaid\s*\n(.*?)^```\s*$", markdown, re.MULTILINE | re.DOTALL
    )
    if len(blocks) != 1:
        raise AssertionError(f"Markdown 应包含一个 Mermaid 代码块：\n{markdown}")
    diagram = blocks[0].strip() + "\n"
    lines = diagram.splitlines()
    if not re.fullmatch(r"flowchart (?:LR|RL|TB|TD|BT)", lines[0]):
        raise AssertionError(f"Mermaid 缺少可渲染的 flowchart 图头：\n{diagram}")

    labels: dict[str, str] = {}
    arrows: list[tuple[str, str]] = []
    group_ids: set[str] = set()
    open_groups: list[str] = []
    for raw_line in lines[1:]:
        line = raw_line.strip()
        if group := SUBGRAPH.fullmatch(line):
            group_id = group[1]
            if group_id in group_ids or group_id in labels:
                raise AssertionError(
                    f"Mermaid 分组 ID 重复或与节点冲突：{group_id}\n{diagram}"
                )
            group_ids.add(group_id)
            open_groups.append(group_id)
        elif line in {"end", "end;"}:
            if not open_groups:
                raise AssertionError(f"Mermaid 分组出现多余的 end：\n{diagram}")
            open_groups.pop()
        elif node := NODE.fullmatch(line):
            node_id, label = node.groups()
            if node_id in labels:
                raise AssertionError(f"Mermaid 节点重复定义：{node_id}\n{diagram}")
            if node_id in group_ids:
                raise AssertionError(
                    f"Mermaid 节点 ID 与分组冲突：{node_id}\n{diagram}"
                )
            labels[node_id] = html.unescape(label)
        elif arrow := EDGE.fullmatch(line):
            arrows.append(arrow.groups())
        elif line and not line.startswith(("classDef ", "class ", "style ", "%%")):
            raise AssertionError(f"Mermaid 出现无法核对的语法：{line!r}\n{diagram}")
    if open_groups:
        raise AssertionError(f"Mermaid 分组未闭合：{open_groups!r}\n{diagram}")

    modules: dict[str, str] = {}
    for node_id, label in labels.items():
        matches = [
            module
            for module in MODULE_PATHS
            if re.search(
                rf"(?<![A-Za-z_0-9./\\]){re.escape(module)}(?![A-Za-z_0-9./\\])", label
            )
        ]
        if len(matches) != 1 or matches[0] in modules:
            raise AssertionError(f"Mermaid 标签没有唯一对应样例模块：{label!r}")
        modules[matches[0]] = node_id
    if set(modules) != expected_modules:
        raise AssertionError(
            f"局部图模块不符：预期 {sorted(expected_modules)!r}，实际 {sorted(modules)!r}"
        )

    reverse = {node_id: module for module, node_id in modules.items()}
    if any(source not in reverse or target not in reverse for source, target in arrows):
        raise AssertionError(f"Mermaid 边引用了未定义节点：{arrows!r}")
    edges = [(reverse[source], reverse[target]) for source, target in arrows]
    if len(edges) != len(set(edges)) or set(edges) != expected_edges:
        raise AssertionError(
            f"静态依赖边、方向或去重不符：预期 {sorted(expected_edges)!r}，实际 {edges!r}"
        )

    details = markdown.replace(blocks[0], "")
    for module in expected_modules:
        if module not in details or MODULE_PATHS[module] not in details:
            raise AssertionError(f"Markdown 模块清单缺少 {module} 的项目相对路径")
    if not re.search(r"静态", details) or not re.search(r"运行时", details):
        raise AssertionError("Markdown 应说明静态依赖不代表运行时调用")
    return modules, diagram


def _exercise(
    executable: str, root: Path, environment: dict[str, str], transcript: list[str]
) -> None:
    project = root / "project"
    index = root / "atlas-index"
    reports = root / "reports"
    _write_project(project)
    sources_before = _sources(project)
    _run(
        ["git", "init", "--quiet", "--template=", str(project)],
        root,
        environment,
        transcript,
    )
    _run(
        [executable, "scan", str(project), "--out", str(index)],
        root,
        environment,
        transcript,
    )
    index_path = index / "index.json"
    index_before = index_path.read_bytes()
    indexed = json.loads(index_before)
    indexed_ids = {module.get("id") for module in indexed.get("modules", [])}
    if not set(MODULE_PATHS) <= indexed_ids:
        raise AssertionError(
            f"真实 scan 未收录完整样例模块：{set(MODULE_PATHS) - indexed_ids}"
        )
    if _sources(project) != sources_before:
        raise AssertionError("scan 修改了样例源码")
    archived = root / "archived-source"
    project.rename(archived)
    print("[通过] 正式 CLI 已扫描临时 Git 项目；源码已移走，后续查询只能复用索引。")
    seen_ids: dict[str, str] = {}
    seen_modules: dict[str, str] = {}

    def query(
        name: str,
        module: str,
        direction: str,
        depth: int,
        expected_modules: set[str],
        expected_edges: set[tuple[str, str]],
        *,
        index_file: bool = False,
    ) -> tuple[dict[str, str], str]:
        output = reports / f"{name}.md"
        result = _run(
            [
                executable,
                "focused-map",
                "--atlas",
                str(index_path if index_file else index),
                "--module",
                module,
                "--direction",
                direction,
                "--depth",
                str(depth),
                "--out",
                str(output),
            ],
            root,
            environment,
            transcript,
        )
        if "已生成" not in result.stdout or str(output) not in result.stdout:
            raise AssertionError(
                f"导出成功提示缺少中文说明或输出路径：{result.stdout!r}"
            )
        markdown = output.read_text(encoding="utf-8")
        module_ids, diagram = _parse_report(markdown, expected_modules, expected_edges)
        for module_id, node_id in module_ids.items():
            if module_id in seen_ids and seen_ids[module_id] != node_id:
                raise AssertionError(
                    f"模块 {module_id} 的 Mermaid ID 随查询范围或方向变化"
                )
            if node_id in seen_modules and seen_modules[node_id] != module_id:
                raise AssertionError(f"Mermaid ID {node_id} 被不同模块复用")
            seen_ids[module_id] = node_id
            seen_modules[node_id] = module_id
        output.with_suffix(".mmd").write_text(diagram, encoding="utf-8")
        return module_ids, markdown

    center = {"app.center"}
    first_level = center | {"app.branch", "app.cycle_a", "app.one.common"}
    second_level = first_level | {"app.middle", "app.cycle_b"}
    first_edges = {
        ("app.center", "app.branch"),
        ("app.center", "app.cycle_a"),
        ("app.center", "app.one.common"),
    }
    cycle_edges = {("app.cycle_a", "app.cycle_b"), ("app.cycle_b", "app.cycle_a")}
    second_edges = first_edges | cycle_edges | {("app.branch", "app.middle")}
    query("dependencies-depth-0", "app.center", "dependencies", 0, center, set())
    query(
        "dependencies-depth-1",
        "app.center",
        "dependencies",
        1,
        first_level,
        first_edges,
    )
    stable_ids, first = query(
        "dependencies-depth-2",
        "app.center",
        "dependencies",
        2,
        second_level,
        second_edges,
    )
    repeated_ids, repeated = query(
        "dependencies-repeat",
        "app.center",
        "dependencies",
        2,
        second_level,
        second_edges,
    )
    if repeated_ids != stable_ids or repeated != first:
        raise AssertionError("相同查询的 Mermaid 节点 ID 或 Markdown 输出不稳定")
    path_ids, _ = query(
        "center-by-path",
        "app/center.py",
        "dependencies",
        2,
        second_level,
        second_edges,
        index_file=True,
    )
    if path_ids != stable_ids:
        raise AssertionError("精确模块 ID 和项目相对路径未解析到同一中心模块")
    print("[通过] 依赖方向的 0/1/2 层范围、循环去重、稳定 ID 和模块路径选择均正确。")

    query("dependents-depth-0", "app.leaf", "dependents", 0, {"app.leaf"}, set())
    query(
        "dependents-depth-1",
        "app.leaf",
        "dependents",
        1,
        {"app.leaf", "app.middle"},
        {("app.middle", "app.leaf")},
    )
    query(
        "dependents-depth-2",
        "app.leaf",
        "dependents",
        2,
        {"app.leaf", "app.middle", "app.branch"},
        {("app.branch", "app.middle"), ("app.middle", "app.leaf")},
    )
    query(
        "dependents-depth-3",
        "app.leaf",
        "dependents",
        3,
        {"app.leaf", "app.middle", "app.branch", "app.center"},
        {
            ("app.center", "app.branch"),
            ("app.branch", "app.middle"),
            ("app.middle", "app.leaf"),
        },
    )
    query(
        "cycle",
        "app.cycle_a",
        "dependencies",
        12,
        {"app.cycle_a", "app.cycle_b"},
        cycle_edges,
    )
    for direction in ("dependencies", "dependents"):
        _, isolated = query(
            f"isolated-{direction}",
            "app.isolated",
            direction,
            2,
            {"app.isolated"},
            set(),
        )
        if not re.search(r"无|没有|未发现|未找到|暂无", isolated):
            raise AssertionError(f"孤立模块缺少合理的空邻居提示：\n{isolated}")
    for package in ("one", "two"):
        module = f"app.{package}.common"
        query(
            f"common-{package}",
            MODULE_PATHS[module],
            "dependencies",
            0,
            {module},
            set(),
        )
    print(
        "[通过] 反向 0/1/2/3 层保持源码边方向；跨范围 ID、循环、孤立及同名路径均正确。"
    )

    for module, depth, expected in (
        ("common.py", "1", ("app.one.common", "app.two.common")),
        ("app.missing", "1", ("app.missing",)),
        ("app.center", "-1", ("层数",)),
    ):
        result = _run(
            [
                executable,
                "focused-map",
                "--atlas",
                str(index),
                "--module",
                module,
                "--depth",
                depth,
            ],
            root,
            environment,
            transcript,
            expect_success=False,
        )
        message = result.stdout + result.stderr
        if not all(value in message for value in expected):
            raise AssertionError(f"无效查询缺少中文诊断或候选模块：{message!r}")
        if not re.search(r"[\u4e00-\u9fff]", message):
            raise AssertionError(f"无效查询未提供中文说明：{message!r}")
    if index_path.read_bytes() != index_before:
        raise AssertionError("focused-map 查询修改了原始索引")
    if project.exists() or _sources(archived) != sources_before:
        raise AssertionError("focused-map 查询重新创建或修改了源码")
    print("[通过] 同名歧义、缺失模块和负层数均失败并给出诊断；索引及源码保持只读。")


def main() -> int:
    arguments = _arguments()
    executable = _executable(arguments.atlas_executable)
    artifacts = (
        arguments.artifacts.expanduser().resolve() if arguments.artifacts else None
    )
    temporary_parent = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()).resolve()
    if temporary_parent.is_relative_to(REPOSITORY):
        raise RuntimeError("TMPDIR 必须位于源码仓库之外，避免临时样例污染或复用本仓库")
    temporary_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-focused-map-", dir=temporary_parent
    ) as temporary:
        root = Path(temporary)
        transcript: list[str] = []
        try:
            _exercise(executable, root, _environment(root), transcript)
        finally:
            if artifacts is not None:
                artifacts.mkdir(parents=True, exist_ok=True)
                reports = root / "reports"
                if reports.is_dir():
                    shutil.copytree(reports, artifacts, dirs_exist_ok=True)
                (artifacts / "commands.log").write_text(
                    "\n".join(transcript), encoding="utf-8"
                )
                print(f"证据已保留：{artifacts}")
    print(
        "聚焦 Mermaid 图冒烟通过：真实已安装 CLI 的扫描、局部图内容和 Markdown 导出均已核对。"
    )
    if artifacts is None:
        print(
            "需要保留 Markdown 和可渲染 .mmd 时，请使用 --artifacts 或 ATLAS_FOCUSED_ARTIFACTS。"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
