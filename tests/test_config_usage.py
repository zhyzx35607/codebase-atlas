from pathlib import Path

from atlas.config_usage import analyze, filter_report


def test_config_usage_reports_static_defaults_and_keeps_dynamic_names_separate(
    tmp_path: Path,
) -> None:
    (tmp_path / "settings.py").write_text(
        "import os as operating_system\n"
        "from os import environ as settings\n"
        'port = operating_system.getenv("APP_PORT", 8080)\n'
        'fallback = settings.get("APP_PORT", default_port)\n'
        'required = operating_system.environ["APP_PORT"]\n'
        'retry = operating_system.getenv("APP_RETRIES", -1)\n'
        'tenant = operating_system.getenv("APP_" + tenant_name)\n',
        encoding="utf-8",
    )

    report = analyze(tmp_path)
    selected = filter_report(report, "APP_PORT")
    uses = selected["variables"][0]["uses"]

    assert len(uses) == 3
    assert uses[0]["default_value"] == "8080"
    assert uses[0]["default_status"] == "字面量"
    assert uses[1]["default_status"] == "默认表达式无法静态确认"
    assert uses[2]["default_status"] == "未提供默认表达式"
    retry = filter_report(report, "APP_RETRIES")["variables"][0]["uses"][0]
    assert retry["default_value"] == "-1"
    assert retry["default_status"] == "字面量"
    assert selected["dynamic"] == []
    assert report["dynamic"][0]["expression"] == "'APP_' + tenant_name"
    assert len(filter_report(report)["dynamic"]) == 1
