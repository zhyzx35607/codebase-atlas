"""按 Git 提交记录汇总目录贡献者并生成离线 HTML 报告。"""

from __future__ import annotations

import html
import re
import subprocess
from collections import defaultdict
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any

_DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}\Z")


def _parse_date(value: str, option: str) -> date:
    if not _DATE_PATTERN.fullmatch(value):
        raise ValueError(f"{option} 日期应使用 YYYY-MM-DD 格式。")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{option} 日期无效：{value}") from error


def _git(root: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *arguments],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode:
        message = result.stderr.strip() or "Git 命令执行失败。"
        raise ValueError(message)
    return result.stdout


def _commit_records(output: str) -> list[dict[str, Any]]:
    commits = []
    for record in output.split("\x1e"):
        if not record.strip():
            continue
        header, separator, path_data = record.partition("\x00")
        fields = header.strip("\n").split("\x1f", 4)
        if len(fields) != 5:
            continue
        commit_hash, author, committed_at, timestamp, subject = fields
        paths = path_data.removeprefix("\n").split("\x00") if separator else []
        files = [path for path in paths if path]
        if files:
            commits.append(
                {
                    "hash": commit_hash,
                    "short_hash": commit_hash[:8],
                    "author": author,
                    "date": committed_at,
                    "timestamp": int(timestamp),
                    "subject": subject,
                    "files": files,
                }
            )
    return commits


def _normalize_directory(directory: str | None) -> str | None:
    if directory is None:
        return None
    path = PurePosixPath(directory)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("--directory 必须是仓库内的相对目录路径。")
    return path.as_posix()


def analyze(
    repo: str | Path,
    *,
    since: str,
    until: str,
    directory: str | None = None,
) -> dict[str, Any]:
    """按提交时间范围汇总每个目录的提交、贡献者和变更文件。"""
    start_date = _parse_date(since, "--since")
    end_date = _parse_date(until, "--until")
    if start_date > end_date:
        raise ValueError("--since 不能晚于 --until。")
    directory = _normalize_directory(directory)

    project = Path(repo).expanduser().resolve()
    if not project.is_dir():
        raise ValueError(f"仓库目录不存在：{project}")
    git_root = Path(_git(project, "rev-parse", "--show-toplevel").strip()).resolve()
    if not git_root.is_dir():
        raise ValueError(f"无法定位 Git 仓库：{project}")

    log = _git(
        git_root,
        "log",
        f"--since-as-filter={since}T00:00:00",
        f"--until={until}T23:59:59",
        "--format=%x1e%H%x1f%an%x1f%cI%x1f%ct%x1f%s",
        "--name-only",
        "--no-renames",
        "-z",
    )
    commits = _commit_records(log)
    if directory not in (None, "."):
        prefix = f"{directory}/"
        commits = [
            {
                **commit,
                "files": [path for path in commit["files"] if path.startswith(prefix)],
            }
            for commit in commits
        ]
        commits = [commit for commit in commits if commit["files"]]
    modules: dict[str, dict[str, Any]] = {}
    for commit in commits:
        seen_modules: set[str] = set()
        for file_path in commit["files"]:
            path = PurePosixPath(file_path)
            module_path = path.parent.as_posix()
            if module_path == ".":
                module_path = "根目录"
            module = modules.setdefault(
                module_path,
                {"path": module_path, "commits": [], "files": set()},
            )
            module["files"].add(file_path)
            if module_path not in seen_modules:
                module["commits"].append(commit)
                seen_modules.add(module_path)

    report_modules = []
    for module in modules.values():
        contributor_commits: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for commit in module["commits"]:
            contributor_commits[commit["author"]].append(commit)
        contributors = []
        for author, author_commits in contributor_commits.items():
            latest = max(author_commits, key=lambda item: item["timestamp"])
            contributors.append(
                {
                    "author": author,
                    "commits": len(author_commits),
                    "latest_date": latest["date"],
                }
            )
        contributors.sort(
            key=lambda item: (-item["commits"], item["author"].casefold())
        )
        recent_commit = max(module["commits"], key=lambda item: item["timestamp"])
        report_modules.append(
            {
                "path": module["path"],
                "commit_count": len(module["commits"]),
                "contributors": contributors,
                "recent_commit": recent_commit,
                "commits": sorted(
                    module["commits"],
                    key=lambda item: item["timestamp"],
                    reverse=True,
                ),
                "files": sorted(module["files"]),
            }
        )
    report_modules.sort(key=lambda item: item["path"].casefold())
    return {
        "project": str(git_root),
        "since": since,
        "until": until,
        "directory": directory,
        "commit_count": len(commits),
        "modules": report_modules,
    }


def render_text(report: dict[str, Any]) -> str:
    """渲染终端摘要。"""
    lines = [
        f"Git 目录贡献者报告（{report['since']} 至 {report['until']}）",
        f"仓库：{report['project']}",
        f"统计目录：{_directory_label(report.get('directory'))}",
        f"提交：{report['commit_count']} 次，目录：{len(report['modules'])} 个",
    ]
    for module in report["modules"]:
        recent = module["recent_commit"]
        lines.append(
            f"\n{module['path']}：{module['commit_count']} 次提交，最近提交 {recent['date']}"
        )
        for contributor in module["contributors"]:
            lines.append(
                f"  {contributor['author']}：{contributor['commits']} 次，"
                f"最近 {contributor['latest_date']}"
            )
        lines.append(f"  最近提交：{recent['subject']}")
        for path in module["files"]:
            lines.append(f"  源码：{path}")
    if not report["modules"]:
        if report.get("directory") is not None:
            lines.append(
                f"目录“{_directory_label(report['directory'])}”在指定时间范围内没有提交记录。"
            )
        else:
            lines.append("指定时间范围内没有包含文件变更的提交。")
    return "\n".join(lines) + "\n"


def _directory_label(directory: str | None) -> str:
    if directory is None:
        return "全部目录"
    if directory == ".":
        return "仓库根目录"
    return f"{directory}（含子目录）"


def render_html(report: dict[str, Any]) -> str:
    """渲染带目录筛选和本地源码链接的独立 HTML 报告。"""

    def esc(value: object) -> str:
        return html.escape(str(value), quote=True)

    module_options = ['<option value="">全部目录</option>']
    sections = []
    project = Path(report["project"])
    for module in report["modules"]:
        path = module["path"]
        module_options.append(f'<option value="{esc(path)}">{esc(path)}</option>')
        contributors = "".join(
            "<tr>"
            f"<td>{esc(item['author'])}</td>"
            f"<td>{item['commits']}</td>"
            f"<td>{esc(item['latest_date'])}</td>"
            "</tr>"
            for item in module["contributors"]
        )
        files = []
        for relative_path in module["files"]:
            source = (project / relative_path).resolve()
            if source.is_file() and source.is_relative_to(project.resolve()):
                files.append(
                    f'<li><a href="{esc(source.as_uri())}">{esc(relative_path)}</a></li>'
                )
            else:
                files.append(f"<li>{esc(relative_path)}</li>")
        commits = "".join(
            "<li>"
            f"<time>{esc(item['date'])}</time> · {esc(item['author'])} · "
            f"{esc(item['subject'])} <code>{esc(item['short_hash'])}</code>"
            "</li>"
            for item in module["commits"]
        )
        recent = module["recent_commit"]
        sections.append(
            f'<section class="module" data-module="{esc(path)}">'
            f"<h2>{esc(path)}</h2>"
            f"<p>{module['commit_count']} 次提交 · 最近 {esc(recent['date'])} · "
            f"{esc(recent['author'])} · {esc(recent['subject'])}</p>"
            "<h3>贡献者</h3><table><thead><tr><th>作者</th><th>提交数</th>"
            f"<th>最近提交</th></tr></thead><tbody>{contributors}</tbody></table>"
            f"<h3>源码路径</h3><ul>{''.join(files)}</ul>"
            f"<details><summary>提交记录（{module['commit_count']}）</summary>"
            f"<ul>{commits}</ul></details></section>"
        )
    if not sections:
        if report.get("directory") is not None:
            empty_message = f"目录“{_directory_label(report['directory'])}”在指定时间范围内没有提交记录。"
        else:
            empty_message = "指定时间范围内没有包含文件变更的提交。"
        sections.append(f'<p class="empty">{esc(empty_message)}</p>')
    script = """
const filter = document.querySelector('#module-filter');
filter.addEventListener('change', () => {
  document.querySelectorAll('[data-module]').forEach(section => {
    section.hidden = filter.value !== '' && section.dataset.module !== filter.value;
  });
});
"""
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Git 目录贡献者报告</title>
<style>
body{{font:16px/1.6 system-ui,sans-serif;max-width:1080px;margin:2rem auto;padding:0 1rem;color:#172033;background:#f5f7fa}}
header,.module{{background:white;border:1px solid #dce3ec;border-radius:12px;padding:1.2rem 1.5rem;margin:1rem 0}}
h1{{margin-top:0}}h2{{border-bottom:1px solid #e3e8ef;padding-bottom:.4rem}}table{{border-collapse:collapse;width:100%}}
th,td{{text-align:left;padding:.45rem .65rem;border-bottom:1px solid #e3e8ef}}a{{color:#1457a6}}code{{color:#536174}}
</style></head><body>
<header><h1>Git 目录贡献者报告</h1>
<p>{esc(report["project"])} · {esc(report["since"])} 至 {esc(report["until"])} · {esc(_directory_label(report.get("directory")))} · {report["commit_count"]} 次提交</p>
<label for="module-filter">按目录筛选</label> <select id="module-filter">{"".join(module_options)}</select></header>
{"".join(sections)}
<script>{script}</script></body></html>
"""


__all__ = ["analyze", "render_html", "render_text"]
