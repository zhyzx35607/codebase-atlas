import os
import subprocess
import sys
import textwrap
from pathlib import Path


def test_env_map_cli_scans_source_and_writes_clickable_reports(tmp_path: Path) -> None:
    project = tmp_path / "sample_project"
    project.mkdir()
    marker = tmp_path / "target_was_imported"
    source = textwrap.dedent(
        f"""\
        from pathlib import Path
        import os as operating_system
        from os import environ as config_env
        from os import getenv as read_setting

        Path({str(marker)!r}).write_text("imported", encoding="utf-8")

        host = operating_system.getenv("ATLAS_HOST", "127.0.0.1")
        timeout = operating_system.environ.get("ATLAS_TIMEOUT", timeout_seconds)
        api_key = config_env["ATLAS_API_KEY"]
        api_token = operating_system.getenv(
            "ATLAS_API_TOKEN", "DEMO_TOKEN_VALUE_SHOULD_NOT_LEAK"
        )
        region = read_setting("ATLAS_REGION", "eu-west-1")
        suffix = "TENANT"
        tenant = operating_system.getenv("ATLAS_" + suffix)
        """
    )
    source_path = project / "settings.py"
    source_path.write_text(source, encoding="utf-8")
    (project / ".env").write_text(
        "ATLAS_HOST=DOTENV_VALUE_MUST_NOT_APPEAR\n", encoding="utf-8"
    )
    output = tmp_path / "reports"

    environment = os.environ.copy()
    environment["ATLAS_HOST"] = "PROCESS_ENV_VALUE_MUST_NOT_APPEAR"
    source_root = str(Path(__file__).resolve().parents[1] / "src")
    environment["PYTHONPATH"] = os.pathsep.join(
        part for part in (source_root, environment.get("PYTHONPATH", "")) if part
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "codebase_atlas",
            "env-map",
            str(project),
            "--output",
            str(output),
        ],
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    )

    terminal = result.stdout
    html_report = (output / "index.html").read_text(encoding="utf-8")
    markdown_report = (output / "env-map.md").read_text(encoding="utf-8")
    assert not marker.exists()
    assert (
        "DEMO_TOKEN_VALUE_SHOULD_NOT_LEAK"
        not in terminal + html_report + markdown_report
    )
    assert (
        "PROCESS_ENV_VALUE_MUST_NOT_APPEAR"
        not in terminal + html_report + markdown_report
    )
    assert (
        "DOTENV_VALUE_MUST_NOT_APPEAR" not in terminal + html_report + markdown_report
    )
    assert "敏感字面量已隐藏" in terminal + html_report + markdown_report
    for name in (
        "ATLAS_HOST",
        "ATLAS_TIMEOUT",
        "ATLAS_API_KEY",
        "ATLAS_REGION",
    ):
        assert name in terminal
        assert name in html_report
        assert name in markdown_report

    assert "127.0.0.1" in terminal
    assert "eu-west-1" in markdown_report
    assert "timeout_seconds" in html_report
    assert "待人工确认" in terminal
    assert "待人工确认" in html_report
    assert "ATLAS_" in html_report

    for line_number, line in enumerate(source.splitlines(), start=1):
        if "ATLAS_HOST" in line or "ATLAS_API_KEY" in line:
            assert f"settings.py:{line_number}" in terminal
            assert f"settings.py#L{line_number}" in html_report

    assert str(output / "index.html") in terminal
    assert str(output / "env-map.md") in terminal
