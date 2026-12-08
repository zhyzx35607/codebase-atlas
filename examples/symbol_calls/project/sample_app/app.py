"""应用入口：组合订单、计费和报表功能。"""

from sample_app.billing import calculate_total as total_for_order
from sample_app.reporting import calculate_total as total_for_report


def build_order(amount: int) -> int:
    """构造订单金额。"""
    return amount + 1


def main(amount: int) -> tuple[int, int]:
    """处理订单并生成报表金额。"""
    order_amount = build_order(amount)
    charged = total_for_order(order_amount)
    displayed = total_for_report(charged)
    return charged, displayed


def invoke_callback(callback, value: int) -> object:
    """展示静态分析无法解析的动态调用。"""
    return callback(value)


def maybe_calculate(value: int) -> int:
    """同名目标未通过显式导入消歧时应保持未解析。"""
    return calculate_total(value)  # noqa: F821


class Worker:
    def dispatch(self, value: int) -> int:
        """复杂方法派发不应被当作确定调用。"""
        return self.execute(value)

    def execute(self, value: int) -> int:
        return value
