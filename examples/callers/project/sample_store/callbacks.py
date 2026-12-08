"""动态调用示例：静态分析无法确定 callback 的目标。"""


def invoke(callback, subtotal: int) -> object:
    """调用运行时传入的回调。"""
    return callback(subtotal)
