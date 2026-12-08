"""服务配置读取示例，供 Atlas 静态扫描。"""

import os as operating_system
from os import environ as process_environment
from os import getenv as read_setting

SERVICE_NAME = operating_system.getenv("ATLAS_SERVICE_NAME", "Atlas 示例服务")
REQUEST_TIMEOUT = read_setting("ATLAS_REQUEST_TIMEOUT", "20")
DATABASE_HOST = process_environment.get("ATLAS_DATABASE_HOST", "127.0.0.1")


def feature_enabled() -> bool:
    """下标读取没有默认值，未设置时由调用者处理 KeyError。"""
    return process_environment["ATLAS_FEATURE_ENABLED"].casefold() == "true"


def tenant_prefix(region: str) -> str:
    """变量名由区域动态拼接，扫描时无法静态确定完整名称。"""
    return read_setting(f"ATLAS_TENANT_{region.upper()}_PREFIX", "tenant")
