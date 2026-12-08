"""第三方库存同步的占位实现。"""


def reconcile_stock(remote: dict[str, int], local: dict[str, int]) -> dict[str, int]:
    # TODO: 记录每次同步的差异，便于运营排查短暂的库存不一致。
    # FIXME: 同步应当按 SKU 分批提交，避免远端限流时整批丢失。
    return {sku: remote.get(sku, quantity) for sku, quantity in local.items()}


def queue_restock_notice(sku: str) -> None:
    # LATER: 将补货提醒加入后台任务队列。
    pass
