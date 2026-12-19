import pytest

from scripts.smoke_compare_ref_impact import _assert_impacts, _assert_json_report


def test_compare_ref_json_report_rejects_non_object() -> None:
    with pytest.raises(TypeError, match="JSON 报告不是对象"):
        _assert_json_report("[]")


def test_compare_ref_report_rejects_non_list_impacts() -> None:
    with pytest.raises(TypeError, match="缺少 impacts 数组"):
        _assert_impacts({"impacts": {}})
