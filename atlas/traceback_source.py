"""Map Python traceback frames to project-local source excerpts."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from atlas.module_reference import _safe_source

_FRAME_PATTERN = re.compile(r'^\s*File "(.+)", line ([1-9][0-9]*)(?:, in (.*?))?\s*$')
_TRACEBACK_HEADER_PATTERN = re.compile(r"Traceback \(most recent call last\):\s*$")


def _source_excerpt(
    root: Path, raw_path: str, line_number: int, context: int
) -> tuple[str, list[dict[str, Any]], str | None]:
    if raw_path.startswith("<") and raw_path.endswith(">"):
        return raw_path, [], "traceback 路径是虚拟文件，未读取本地源码。"

    try:
        source_path, source = _safe_source(root, raw_path)
    except ValueError as error:
        message = str(error)
        if "超出项目目录" in message:
            warning = "源码路径超出指定源码根目录，未读取源码。"
        elif "源码文件不存在" in message:
            warning = "源码文件不存在或不是普通文件，未读取源码。"
        else:
            warning = "无法读取源码文件，路径可能无效或文件编码无法解码。"
        display_path = Path(raw_path).as_posix()
        return display_path, [], warning
    except (OSError, RuntimeError):
        return raw_path, [], "无法读取源码文件，路径可能无效或文件编码无法解码。"

    display_path = source_path.relative_to(root).as_posix()
    source_lines = re.split(r"\r\n|\r|\n", source)
    if source_lines == [""]:
        source_lines = []
    elif source.endswith(("\r", "\n")):
        source_lines.pop()
    if line_number > len(source_lines):
        return display_path, [], f"目标行超出文件范围（共 {len(source_lines)} 行）。"

    start = max(1, line_number - context)
    end = min(len(source_lines), line_number + context)
    excerpt = [
        {
            "line": current_line,
            "text": source_lines[current_line - 1],
            "is_exception": current_line == line_number,
        }
        for current_line in range(start, end + 1)
    ]
    return display_path, excerpt, None


def analyze(
    traceback_path: str | Path,
    source_root: str | Path,
    *,
    context: int = 2,
) -> dict[str, Any]:
    """Read a traceback and resolve its frames only under ``source_root``."""
    if context < 0:
        raise ValueError("上下文行数必须为非负整数")

    try:
        traceback_file = Path(traceback_path).expanduser().resolve()
    except RuntimeError as error:
        raise ValueError(f"无法解析 traceback 文件路径：{traceback_path}") from error
    try:
        root = Path(source_root).expanduser().resolve()
    except RuntimeError as error:
        raise ValueError(f"无法解析 source-root 目录：{source_root}") from error
    if not root.is_dir():
        raise ValueError(f"source-root 目录不存在或不是目录：{root}")
    try:
        traceback_text = traceback_file.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        raise ValueError(f"无法读取 traceback 文件：{traceback_file}") from error

    traceback_lines = traceback_text.splitlines()
    is_standard_traceback = any(
        _TRACEBACK_HEADER_PATTERN.search(line) for line in traceback_lines
    )
    parsed = []
    exception_line = ""
    in_traceback = False
    if is_standard_traceback:
        for raw_line in traceback_lines:
            if _TRACEBACK_HEADER_PATTERN.search(raw_line):
                in_traceback = True
                continue
            if not in_traceback:
                continue
            match = _FRAME_PATTERN.match(raw_line)
            if match is not None:
                parsed.append(
                    {
                        "raw": raw_line.strip(),
                        "path": match.group(1),
                        "line": int(match.group(2)),
                        "function": match.group(3) or "<module>",
                    }
                )
            elif raw_line.strip() and not raw_line[0].isspace():
                exception_line = raw_line.strip()
                in_traceback = False
    frames = []
    for index, frame in enumerate(parsed):
        display_path, excerpt, warning = _source_excerpt(
            root, frame["path"], frame["line"], context
        )
        frames.append(
            {
                "index": index + 1,
                "raw": frame["raw"],
                "display_path": display_path,
                "line": frame["line"],
                "function": frame["function"],
                "is_exception": index == len(parsed) - 1,
                "status": "unavailable" if warning else "available",
                "message": warning,
                "excerpt": excerpt,
            }
        )

    return {
        "traceback": str(traceback_file),
        "source_root": str(root),
        "exception": exception_line,
        "frames": frames,
    }


def _display_text(value: Any) -> str:
    text = str(value)
    return "".join(
        char if char == "\t" or char.isprintable() else repr(char)[1:-1]
        for char in text
    )


def _markdown_text(value: Any) -> str:
    text = _display_text(value)
    for character in "\\`*_{}[]()#+-.!|":
        text = text.replace(character, f"\\{character}")
    return text.replace("<", "&lt;").replace(">", "&gt;")


def _backticks(text: str, minimum: int = 1) -> str:
    longest = max(
        (len(match.group(0)) for match in re.finditer(r"`+", text)), default=0
    )
    return "`" * max(minimum, longest + 1)


def _code_span(text: str) -> str:
    fence = _backticks(text)
    padding = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{padding}{text}{padding}{fence}"


def render_terminal(report: dict[str, Any]) -> str:
    """Render an ordered list of traceback frames and their source excerpts."""
    lines = ["Traceback 源码导航", f"异常：{_display_text(report['exception'])}", ""]
    if not report["frames"]:
        lines.append("未识别到标准 Python traceback 帧。")
    for frame in report["frames"]:
        marker = " [最终报错帧]" if frame["is_exception"] else ""
        lines.extend(
            [
                f"[{frame['index']}]{marker} {_display_text(frame['raw'])}",
                f"    源码：{_display_text(frame['display_path'])}:{frame['line']}",
            ]
        )
        if frame["status"] != "available":
            lines.append(f"    警告：{_display_text(frame['message'])}")
        for excerpt in frame["excerpt"]:
            prefix = ">" if excerpt["is_exception"] else " "
            lines.append(
                f"{prefix} {excerpt['line']} | {_display_text(excerpt['text'])}"
            )
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def render_markdown(report: dict[str, Any]) -> str:
    """Render Markdown while keeping traceback and source text inert."""
    lines = [
        "# Traceback 源码导航",
        "",
        f"**异常：** {_markdown_text(report['exception'])}",
        "",
    ]
    if not report["frames"]:
        lines.extend(["未识别到标准 Python traceback 帧。", ""])
    for frame in report["frames"]:
        marker = " [最终报错帧]" if frame["is_exception"] else ""
        location = f"{frame['display_path']}:{frame['line']} in {frame['function']}"
        lines.extend(
            [
                f"## {frame['index']}.{marker} {_code_span(_display_text(location))}",
                "",
            ]
        )
        lines.append(_code_span(_display_text(frame["raw"])))
        lines.append("")
        if frame["status"] != "available":
            lines.extend([f"警告：{_markdown_text(frame['message'])}", ""])
        if frame["excerpt"]:
            source = "\n".join(
                f"{'>' if item['is_exception'] else ' '} {item['line']:>4} | "
                f"{_display_text(item['text'])}"
                for item in frame["excerpt"]
            )
            fence = _backticks(source, minimum=3)
            lines.extend([fence + "text", source, fence, ""])
    return "\n".join(lines).rstrip("\n") + "\n"


__all__ = ["analyze", "render_markdown", "render_terminal"]
