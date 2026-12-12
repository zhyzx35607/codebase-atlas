"""按环境变量名查询 Python 源码中的静态读取位置。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from atlas.env_map import analyze as _analyze_env_map
from codebase_atlas.indexer import project_source_files


def analyze(
    project: str | Path, *, index: dict[str, Any] | None = None
) -> dict[str, Any]:
    """静态扫描项目环境变量读取，不导入或执行目标代码。"""
    root = Path(project).expanduser().resolve()
    if index is None:
        source_paths = {
            path.relative_to(root).as_posix()
            for path in project_source_files(root)
            if path.suffix == ".py"
        }
    else:
        source_paths = {module["path"] for module in index["modules"]}
    return _analyze_env_map(root, source_paths=source_paths)


def filter_report(report: dict[str, Any], name: str | None = None) -> dict[str, Any]:
    """列出全部读取点或按完整变量名筛选静态确定的读取点。

    查询指定名称时会隐藏动态变量名记录，因为无法静态证明它与查询名相同。
    """
    filtered = dict(report)
    if name is None:
        filtered["variables"] = list(report["variables"])
        filtered["dynamic"] = list(report["dynamic"])
    else:
        filtered["variables"] = [
            variable for variable in report["variables"] if variable["name"] == name
        ]
        filtered["dynamic"] = []
    return filtered
