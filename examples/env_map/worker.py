"""后台工作进程配置示例。"""

import os

environment = os.environ


def queue_name() -> str:
    return environment.get("ATLAS_WORKER_QUEUE", "default")
