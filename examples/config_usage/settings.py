"""展示同一变量的多处读取和没有默认值的下标读取。"""

import os


def port_from_settings() -> str:
    """第二个 APP_PORT 读取点，默认值与 app.py 中的设置不同。"""
    return os.environ.get("APP_PORT", "8080")


def required_port() -> str:
    """下标读取没有静态默认值，缺失时由 Python 抛出 KeyError。"""
    return os.environ["APP_PORT"]


def read_prefixed(suffix: str) -> str | None:
    """拼接后的变量名依赖运行时参数，不能静态确定。"""
    return os.environ.get(f"APP_{suffix}", "动态默认值")


def timeout(fallback: str) -> str:
    """调用者提供默认值，静态扫描不能确定它的内容。"""
    return os.getenv("APP_TIMEOUT", fallback)
