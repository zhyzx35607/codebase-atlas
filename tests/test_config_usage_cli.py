from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path


def test_config_usage_cli_reports_static_reads_without_loading_project(
    tmp_path: Path,
) -> None:
    project = tmp_path / "sample_project"
    project.mkdir()
    marker = tmp_path / "project_was_executed"
    source = textwrap.dedent(
        f"""\
        import os as operating_system
        from os import environ as config_env
        from os import getenv as read_setting

        from pathlib import Path
        Path({str(marker)!r}).write_text("executed", encoding="utf-8")

        port_one = operating_system.getenv("APP_PORT", 5000)
        port_two = operating_system.environ.get("APP_PORT", "5010")
        port_three = config_env.get("APP_PORT")
        port_four = read_setting("APP_PORT", default=port_default)
        api_token = operating_system.environ["APP_TOKEN"]
        suffix = "TOKEN"
        dynamic_value = operating_system.getenv("APP_" + suffix)
        """
    )
    (project / "settings.py").write_text(source, encoding="utf-8")
    (project / ".env").write_text(
        "APP_PORT=DOTENV_VALUE_MUST_NOT_APPEAR\n", encoding="utf-8"
    )
    output_path = tmp_path / "config-usage.txt"

    environment = os.environ.copy()
    environment["APP_PORT"] = "PROCESS_ENV_VALUE_MUST_NOT_APPEAR"
    source_root = str(Path(__file__).resolve().parents[1] / "src")
    environment["PYTHONPATH"] = os.pathsep.join(
        part for part in (source_root, environment.get("PYTHONPATH", "")) if part
    )

    def run_config_usage() -> tuple[str, str]:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "codebase_atlas",
                "config-usage",
                str(project),
                "--name",
                "APP_PORT",
                "--output",
                str(output_path),
            ],
            check=True,
            capture_output=True,
            text=True,
            env=environment,
        )
        assert output_path.is_file()
        assert result.stdout.strip()
        report_file = output_path.read_text(encoding="utf-8")
        assert report_file.strip()
        return result.stdout, report_file

    first_stdout, first_report = run_config_usage()
    environment["APP_PORT"] = "A_DIFFERENT_PROCESS_VALUE"
    second_stdout, second_report = run_config_usage()

    assert not marker.exists()
    assert first_stdout == second_stdout
    assert first_report == second_report

    for report in (first_stdout, first_report):
        assert "APP_PORT" in report
        assert "5000" in report
        assert "5010" in report
        assert "字面量" in report
        assert "未提供默认表达式" in report
        assert "APP_TOKEN" not in report
        assert "PROCESS_ENV_VALUE_MUST_NOT_APPEAR" not in report
        assert "DOTENV_VALUE_MUST_NOT_APPEAR" not in report

    for line_number, line in enumerate(source.splitlines(), start=1):
        if '"APP_PORT"' in line:
            location = f"settings.py:{line_number}"
            assert location in first_stdout
            assert location in first_report


def test_config_usage_cli_marks_defaults_and_dynamic_names(tmp_path: Path) -> None:
    project = tmp_path / "sample_project"
    project.mkdir()
    source = textwrap.dedent(
        """\
        import os

        value = os.getenv("APP_TIMEOUT", timeout_default)
        dynamic_name = "APP_" + suffix
        dynamic_value = os.environ.get(dynamic_name, "fallback")
        """
    )
    (project / "settings.py").write_text(source, encoding="utf-8")
    source_root = str(Path(__file__).resolve().parents[1] / "src")
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        part for part in (source_root, environment.get("PYTHONPATH", "")) if part
    )

    result = subprocess.run(
        [sys.executable, "-m", "codebase_atlas", "config-usage", str(project)],
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    )

    assert "APP_TIMEOUT" in result.stdout
    assert "默认表达式无法静态确认" in result.stdout
    assert "未提供默认表达式" in result.stdout
    assert "dynamic_name" in result.stdout
    assert "fallback" in result.stdout
    assert "无法静态确定" in result.stdout or "动态" in result.stdout
    assert "dynamic_name" not in result.stdout.split("APP_TIMEOUT", 1)[0]
