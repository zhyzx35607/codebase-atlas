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
        'tenant = operating_system.getenv("APP_" + tenant_name)\n'
        'nullable = operating_system.environ.get(key="APP_NULL_DEFAULT", default=None)\n'
        "dynamic_index = operating_system.environ[dynamic_env_name]\n"
        'operating_system.environ["APP_WRITTEN"] = "ignored"\n'
        'del operating_system.environ["APP_REMOVED"]\n',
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
    nullable = filter_report(report, "APP_NULL_DEFAULT")["variables"][0]["uses"][0]
    assert nullable["access"] == "os.environ.get"
    assert nullable["default_value"] == "None"
    assert nullable["default_status"] == "字面量"
    assert selected["dynamic"] == []
    dynamic = {use["expression"]: use for use in report["dynamic"]}
    assert dynamic["'APP_' + tenant_name"]["access"] == "os.getenv"
    assert dynamic["dynamic_env_name"]["access"] == "os.environ[]"
    assert len(filter_report(report)["dynamic"]) == 2
    assert "APP_WRITTEN" not in {item["name"] for item in report["variables"]}
    assert "APP_REMOVED" not in {item["name"] for item in report["variables"]}
    assert filter_report(report, "dynamic_env_name")["variables"] == []
    assert filter_report(report, "dynamic_env_name")["dynamic"] == []


def test_config_usage_reads_only_python_files_from_the_given_index(
    tmp_path: Path,
) -> None:
    (tmp_path / "indexed.py").write_text(
        'import os\nvalue = os.getenv("INDEXED_SETTING")\n', encoding="utf-8"
    )
    (tmp_path / "unindexed.py").write_text(
        'import os\nvalue = os.getenv("UNINDEXED_SETTING")\n', encoding="utf-8"
    )

    report = analyze(
        tmp_path,
        index={"modules": [{"path": "indexed.py"}]},
    )

    assert [variable["name"] for variable in report["variables"]] == ["INDEXED_SETTING"]
