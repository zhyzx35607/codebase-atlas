from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "examples" / "history_view"
COMMITS = (
    "feat: 新增商品价格查询",
    "feat: 支持批量折扣计算",
    "fix: 校验购买数量并调整折扣",
)


def run(*command: str) -> str:
    environment = os.environ.copy()
    environment.setdefault("TMPDIR", str(ROOT / ".tmp"))
    environment.setdefault(
        "UV_PROJECT_ENVIRONMENT", str(Path(environment["TMPDIR"]) / "venv")
    )
    result = subprocess.run(
        command,
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    )
    return result.stdout


def main() -> None:
    os.environ.setdefault("TMPDIR", str(ROOT / ".tmp"))
    Path(os.environ["TMPDIR"]).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="atlas-history-view-") as directory:
        repo = Path(directory) / "repository"
        run("sh", str(FIXTURE / "setup_git.sh"), str(repo))
        run(
            "uv",
            "run",
            "atlas",
            "scan",
            str(repo),
            "--out",
            str(repo / ".atlas"),
        )

        reports = (
            ("src/catalog.py", "catalog-history.html", COMMITS),
            ("price_for", "price-for-history.html", COMMITS),
            ("Catalog", "catalog-class-history.html", COMMITS),
        )
        for query, filename, expected_commits in reports:
            report_path = repo / ".atlas" / filename
            output = run(
                "uv",
                "run",
                "atlas",
                "history",
                "view",
                query,
                "--repo",
                str(repo),
                "--atlas",
                str(repo / ".atlas"),
                "--html",
                str(report_path),
            )
            html = report_path.read_text(encoding="utf-8")
            assert "src/catalog.py#L" in html
            assert "price_for" in html
            assert "<details>" in html
            assert "跳到当前源码" in html
            assert all(
                subject in output and subject in html for subject in expected_commits
            )
            print(output, end="")
            print(f"离线报告已生成并读取：{report_path}")


if __name__ == "__main__":
    main()
