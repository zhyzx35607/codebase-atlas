"""供第三方插件使用的公开扩展入口。"""

__all__ = ["plugin_hook"]


def plugin_hook(event: str) -> str:
    """外部插件可调用此函数；本仓库中没有调用点。"""
    return f"received:{event}"
