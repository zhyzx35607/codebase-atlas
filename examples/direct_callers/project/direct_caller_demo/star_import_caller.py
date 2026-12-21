"""星号导入没有足够明确的静态目标信息。"""

# ruff: noqa: F403, F405

from .pricing import *


def star_import_caller(value: int):
    return target(value)
