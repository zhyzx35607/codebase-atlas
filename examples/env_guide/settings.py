"""演示不同导入方式、重复读取和动态名称的环境变量配置。"""

import os as operating_system
from os import environ as environment
from os import getenv as get_environment


def load_settings() -> dict[str, str | None]:
    service_name = get_environment("ATLAS_SERVICE_NAME", "Atlas 示例服务")
    timeout = operating_system.getenv("ATLAS_TIMEOUT", "15")
    database_host = environment.get("ATLAS_DATABASE_HOST", "127.0.0.1")
    database_port = environment["ATLAS_DATABASE_PORT"]

    # 同一变量重复读取时，指南应合并名称并保留两个源码位置。
    log_level = get_environment("ATLAS_LOG_LEVEL", "INFO")
    fallback_log_level = operating_system.getenv("ATLAS_LOG_LEVEL", "WARNING")

    # 拼接结果取决于运行时，因此扫描器无法静态确定变量名。
    prefix = operating_system.getenv("ATLAS_TENANT_PREFIX", "ATLAS")
    tenant_variable = f"{prefix}_TENANT"
    tenant = environment.get(tenant_variable, "示例租户")

    return {
        "service_name": service_name,
        "timeout": timeout,
        "database_host": database_host,
        "database_port": database_port,
        "log_level": log_level or fallback_log_level,
        "tenant": tenant,
    }
