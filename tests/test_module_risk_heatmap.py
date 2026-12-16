from __future__ import annotations

import os
import subprocess
from pathlib import Path

from atlas.module_risk_heatmap import analyze, render_text


def _git(repository: Path, *arguments: str, date: str | None = None) -> str:
    environment = os.environ.copy()
    if date is not None:
        environment["GIT_AUTHOR_DATE"] = f"{date}T09:00:00+00:00"
        environment["GIT_COMMITTER_DATE"] = f"{date}T09:00:00+00:00"
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    )
    return result.stdout.strip()


def _init_repository(repository: Path) -> None:
    repository.mkdir()
    _git(repository, "init", "-q")
    _git(repository, "config", "user.name", "Atlas Fixture")
    _git(repository, "config", "user.email", "fixture@example.test")


def _commit(repository: Path, message: str, date: str) -> None:
    _git(repository, "add", ".")
    _git(repository, "commit", "-qm", message, date=date)


def test_analyze_ranks_frequently_changed_connected_module_above_simple_module(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "project"
    _init_repository(repository)
    sources = {
        "app/config.py": "VALUE = 1\n",
        "app/storage.py": "def load():\n    return None\n",
        "app/core.py": (
            "import app.config\n"
            "import app.storage\n"
            "\n"
            "def calculate(value):\n"
            "    return value + app.config.VALUE\n"
        ),
        "app/api.py": "import app.core\n\ndef handle(value):\n    return app.core.calculate(value)\n",
        "app/jobs.py": "import app.core\n\ndef run(value):\n    return app.core.calculate(value)\n",
        "app/admin.py": "import app.core\n\ndef inspect(value):\n    return app.core.calculate(value)\n",
        "app/quiet.py": "def standalone():\n    return None\n",
    }
    for relative_path, source in sources.items():
        path = repository / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    _commit(repository, "add application modules", "2024-01-01")

    core_path = repository / "app/core.py"
    for index, date in enumerate(("2024-01-05", "2024-01-10", "2024-01-15"), 1):
        core_path.write_text(
            "import app.config\n"
            "import app.storage\n"
            "\n"
            "def calculate(value):\n"
            f"    return value + app.config.VALUE + {index}\n",
            encoding="utf-8",
        )
        _commit(repository, f"update core {index}", date)

    quiet_path = repository / "app/quiet.py"
    quiet_path.write_text(
        "def standalone():\n    return 'still independent'\n", encoding="utf-8"
    )
    _commit(repository, "update standalone module", "2024-01-20")

    report = analyze(repository)
    modules = {module["path"]: module for module in report["modules"]}
    core = modules["app/core.py"]
    quiet = modules["app/quiet.py"]

    assert report["commit_count"] == 5
    assert core["commit_frequency"] > quiet["commit_frequency"]
    assert core["dependency_complexity"] > quiet["dependency_complexity"]
    assert core["risk_score"] > quiet["risk_score"]
    assert report["modules"].index(core) < report["modules"].index(quiet)


def test_analyze_filters_commits_by_inclusive_date_window(tmp_path: Path) -> None:
    repository = tmp_path / "project"
    _init_repository(repository)
    source = repository / "app.py"
    source.write_text("def calculate():\n    return 1\n", encoding="utf-8")
    _commit(repository, "add calculator", "2024-01-05")

    source.write_text("def calculate():\n    return 2\n", encoding="utf-8")
    _commit(repository, "update calculator", "2024-01-12")

    all_history = analyze(repository)
    one_day = analyze(repository, since="2024-01-12", until="2024-01-12")
    empty_window = analyze(repository, since="2024-02-01", until="2024-02-02")

    assert all_history["commit_count"] == 2
    assert one_day["commit_count"] == 1
    assert one_day["modules"][0]["commit_frequency"] == 1
    assert empty_window["commit_count"] == 0
    assert empty_window["empty_history"] is True
    assert "没有可统计的模块变更提交" in render_text(empty_window)


def test_analyze_reports_friendly_state_for_uncommitted_and_empty_projects(
    tmp_path: Path,
) -> None:
    no_history = tmp_path / "no-history"
    _init_repository(no_history)
    (no_history / "app.py").write_text(
        "def run():\n    return None\n", encoding="utf-8"
    )

    history_report = analyze(no_history)
    assert history_report["commit_count"] == 0
    assert history_report["empty_history"] is True
    assert "没有可统计的模块变更提交" in render_text(history_report)

    no_modules = tmp_path / "no-modules"
    _init_repository(no_modules)
    (no_modules / "README.md").write_text("No source modules.\n", encoding="utf-8")
    _commit(no_modules, "add documentation only", "2024-01-01")

    empty_report = analyze(no_modules)
    assert empty_report["modules"] == []
    assert empty_report["empty_history"] is True
    assert "没有发现可分析的模块" in render_text(empty_report)
