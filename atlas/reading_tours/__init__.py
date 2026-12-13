"""保存并导出按步骤阅读源码的轻量路线。"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any


def _project_root(project: str | Path) -> Path:
    root = Path(project).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"项目目录不存在：{root}")
    return root


def _safe_source_path(root: Path, source_path: str | Path) -> tuple[Path, str]:
    candidate = Path(source_path).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    try:
        relative = resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError("源码文件必须位于项目目录内") from exc
    if not resolved.is_file():
        raise ValueError(f"源码文件不存在：{relative.as_posix()}")
    return resolved, relative.as_posix()


def _read_lines(root: Path, source_path: str | Path) -> tuple[str, list[str]]:
    path, relative = _safe_source_path(root, source_path)
    try:
        return relative, path.read_text(encoding="utf-8").splitlines(keepends=True)
    except UnicodeDecodeError as exc:
        raise ValueError(f"源码文件不是 UTF-8 文本：{relative}") from exc


def _excerpt(
    root: Path, source_path: str | Path, start_line: int, end_line: int
) -> tuple[str, str, str]:
    relative, lines = _read_lines(root, source_path)
    if start_line < 1 or end_line < start_line or end_line > len(lines):
        raise ValueError(
            f"行范围无效：{relative}:{start_line}-{end_line}；文件共 {len(lines)} 行"
        )
    text = "".join(lines[start_line - 1 : end_line])
    context = "".join(lines[max(0, start_line - 3) : start_line - 1])
    context += "\0"
    context += "".join(lines[end_line : min(len(lines), end_line + 2)])
    return (
        text,
        hashlib.sha256(text.encode("utf-8")).hexdigest(),
        hashlib.sha256(context.encode("utf-8")).hexdigest(),
    )


def _slug(name: str) -> str:
    value = re.sub(r"[^\w.-]+", "-", name.strip(), flags=re.UNICODE).strip(".-_")
    return value or "reading-tour"


def _write(tour_path: str | Path, tour: dict[str, Any]) -> None:
    path = Path(tour_path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(tour, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def create_tour(project: str | Path, name: str, path: str | Path | None = None) -> Path:
    """创建仓库内可版本管理的 JSON 阅读路线。"""
    root = _project_root(project)
    if not name.strip():
        raise ValueError("路线名称不能为空")
    target = (
        Path(path).expanduser()
        if path
        else root / "reading_tours" / f"{_slug(name)}.json"
    )
    if not target.is_absolute():
        target = root / target
    target = target.resolve()
    if target.exists():
        raise ValueError(f"路线文件已存在：{target}")
    tour = {"version": 1, "name": name.strip(), "project": root.name, "steps": []}
    _write(target, tour)
    return target


def load_tour(path: str | Path) -> dict[str, Any]:
    tour_path = Path(path).expanduser().resolve()
    try:
        tour = json.loads(tour_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"路线文件不存在：{tour_path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"路线文件格式错误：{tour_path}") from exc
    if (
        not isinstance(tour, dict)
        or tour.get("version") != 1
        or not isinstance(tour.get("steps"), list)
    ):
        raise ValueError(f"不支持的路线文件格式：{tour_path}")
    return tour


def _next_step_id(tour: dict[str, Any]) -> str:
    used = {str(item.get("id", "")) for item in tour["steps"]}
    number = 1
    while f"step-{number}" in used:
        number += 1
    return f"step-{number}"


def _append_step(
    project: str | Path,
    tour_path: str | Path,
    source_path: str | Path,
    start_line: int,
    end_line: int,
    explanation: str,
    *,
    source_type: str,
    symbol_id: str | None = None,
    symbol_query: str | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    root = _project_root(project)
    if not explanation.strip():
        raise ValueError("请填写这一步的简体中文说明")
    relative = _safe_source_path(root, source_path)[1]
    excerpt, fingerprint, context_fingerprint = _excerpt(
        root, relative, start_line, end_line
    )
    tour = load_tour(tour_path)
    step = {
        "id": _next_step_id(tour),
        "title": (title or (symbol_query or relative)).strip(),
        "explanation": explanation.strip(),
        "source": {
            "type": source_type,
            "path": relative,
            "start_line": start_line,
            "end_line": end_line,
            "symbol_id": symbol_id,
            "symbol_query": symbol_query,
            "sha256": fingerprint,
        },
    }
    if source_type == "range":
        step["source"]["context_sha256"] = context_fingerprint
    if not excerpt:
        raise ValueError("源码摘录不能为空")
    tour["steps"].append(step)
    _write(tour_path, tour)
    return step


def add_symbol_step(
    project: str | Path,
    tour_path: str | Path,
    symbol_query: str,
    explanation: str,
    path_filter: str | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    """通过已有 Atlas 符号索引定位并加入函数、类或配置符号。"""
    from codebase_atlas.indexer import index_project

    root = _project_root(project)
    query = symbol_query.strip()
    if not query:
        raise ValueError("请提供符号名称或 ID")
    symbols = index_project(root)["symbols"]
    matches = [
        symbol
        for symbol in symbols
        if query
        in {
            symbol.get("id"),
            symbol.get("name"),
            symbol.get("qualname"),
            f"{symbol.get('module')}:{symbol.get('qualname')}",
        }
        and (not path_filter or path_filter in symbol.get("path", ""))
    ]
    if not matches:
        raise ValueError(f"索引中没有找到符号“{query}”；请先检查名称或运行 atlas scan")
    if len(matches) > 1:
        locations = "、".join(
            f"{item['path']}:{item['lineno']}" for item in matches[:5]
        )
        raise ValueError(
            f"符号“{query}”有多个匹配项，请用 --path-filter 缩小范围：{locations}"
        )
    symbol = matches[0]
    start = int(symbol.get("start_lineno") or symbol["lineno"])
    end = int(symbol.get("end_lineno") or symbol["lineno"])
    return _append_step(
        root,
        tour_path,
        symbol["path"],
        start,
        end,
        explanation,
        source_type="symbol",
        symbol_id=str(symbol["id"]),
        symbol_query=query,
        title=title or str(symbol.get("qualname") or symbol["name"]),
    )


def add_range_step(
    project: str | Path,
    tour_path: str | Path,
    source_path: str | Path,
    start_line: int,
    end_line: int,
    explanation: str,
    title: str | None = None,
) -> dict[str, Any]:
    """按相对文件路径和闭区间行号加入源码步骤。"""
    root = _project_root(project)
    relative = _safe_source_path(root, source_path)[1]
    return _append_step(
        root,
        tour_path,
        relative,
        int(start_line),
        int(end_line),
        explanation,
        source_type="range",
        title=title or f"{relative}:{start_line}-{end_line}",
    )


def list_tours(project: str | Path) -> list[dict[str, Any]]:
    """列出项目 reading_tours 目录中的路线。"""
    root = _project_root(project)
    directory = root / "reading_tours"
    if not directory.is_dir():
        return []
    result = []
    for path in sorted(directory.glob("*.json")):
        tour = load_tour(path)
        result.append(
            {
                "name": tour.get("name", path.stem),
                "path": path,
                "step_count": len(tour["steps"]),
            }
        )
    return result


def _find_step(tour: dict[str, Any], step_id: str) -> dict[str, Any]:
    for step in tour["steps"]:
        if step.get("id") == step_id:
            return step
    raise ValueError(f"路线中没有步骤：{step_id}")


def update_step(
    path: str | Path,
    step_id: str,
    explanation: str | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    """修改步骤说明或标题。"""
    if explanation is None and title is None:
        raise ValueError("请提供新的说明或标题")
    tour = load_tour(path)
    step = _find_step(tour, step_id)
    if explanation is not None:
        if not explanation.strip():
            raise ValueError("步骤说明不能为空")
        step["explanation"] = explanation.strip()
    if title is not None:
        if not title.strip():
            raise ValueError("步骤标题不能为空")
        step["title"] = title.strip()
    _write(path, tour)
    return step


def move_step(path: str | Path, step_id: str, position: int) -> dict[str, Any]:
    """将步骤移动到从 1 开始的位置。"""
    tour = load_tour(path)
    step = _find_step(tour, step_id)
    if position < 1 or position > len(tour["steps"]):
        raise ValueError(f"目标顺序应在 1 到 {len(tour['steps'])} 之间")
    tour["steps"].remove(step)
    tour["steps"].insert(position - 1, step)
    _write(path, tour)
    return step


def remove_step(path: str | Path, step_id: str) -> dict[str, Any]:
    """移除指定步骤。"""
    tour = load_tour(path)
    step = _find_step(tour, step_id)
    tour["steps"].remove(step)
    _write(path, tour)
    return step


def _fresh_index(root: Path) -> dict[str, dict[str, Any]]:
    from codebase_atlas.indexer import index_project

    return {symbol["id"]: symbol for symbol in index_project(root)["symbols"]}


def export_html(
    project: str | Path, tour_path: str | Path, output_path: str | Path
) -> Path:
    """导出独立 HTML；位置失效时只显示维护提示，不显示猜测的源码。"""
    from .render import render_html

    root = _project_root(project)
    tour = load_tour(tour_path)
    output = Path(output_path).expanduser().resolve()
    html = render_html(root, tour, _fresh_index(root))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html, encoding="utf-8")
    return output


__all__ = [
    "add_range_step",
    "add_symbol_step",
    "create_tour",
    "export_html",
    "list_tours",
    "load_tour",
    "move_step",
    "remove_step",
    "update_step",
]
