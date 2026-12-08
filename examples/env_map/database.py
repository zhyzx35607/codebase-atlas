"""数据库连接池配置示例。"""

from os import environ as env


def connection_pool_size() -> int:
    return int(env.get("ATLAS_DATABASE_POOL_SIZE", "8"))


def database_password() -> str:
    return env["ATLAS_DATABASE_PASSWORD"]
