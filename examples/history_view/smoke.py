from __future__ import annotations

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
    result = subprocess.run(
        command,
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def main() -> None:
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
            ("src/catalog.py", "catalog-history.html", "src/catalog.py"),
            ("price_for", "price-for-history.html", "src/catalog.py"),
        )
        for query, filename, source_location in reports:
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
            assert source_location in html
            assert "price_for" in html
            assert all(subject in output and subject in html for subject in COMMITS)
            print(output, end="")
            print(f"离线报告已生成并读取：{report_path}")


if __name__ == "__main__":
    main()
