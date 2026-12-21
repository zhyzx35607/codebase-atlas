"""与定价目标同名、但不相关的函数。"""


def target(value: int) -> int:
    return -value


def unrelated_same_name_caller(value: int) -> int:
    return target(value)
