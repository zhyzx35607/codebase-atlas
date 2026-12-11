"""配置读取示例，文件只供 Atlas 做静态分析。"""

import os


def preferred_port() -> str:
    """读取带有明确默认值的端口。"""
    return os.getenv("APP_PORT", "8000")


def read_runtime_variable(name: str) -> str | None:
    """变量名由调用者提供，静态扫描无法确定具体名称。"""
    return os.getenv(name)
