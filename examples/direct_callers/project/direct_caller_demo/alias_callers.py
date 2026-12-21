"""通过函数别名和模块别名调用目标。"""

from . import pricing as pricing_module
from .pricing import target as renamed_target


def imported_alias_caller(value: int) -> int:
    return renamed_target(value)


def module_alias_caller(value: int) -> int:
    return pricing_module.target(value)


def locally_shadowed_caller(renamed_target, value: int):
    return renamed_target(value)
