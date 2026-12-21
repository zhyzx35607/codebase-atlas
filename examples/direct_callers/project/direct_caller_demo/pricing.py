"""订单定价逻辑及直接调用者查询目标。"""


def target(value: int, callback=None) -> int:
    if callback is not None:
        return callback(value)
    return value


def same_module_caller(value: int) -> int:
    return target(value)
