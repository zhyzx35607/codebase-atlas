"""可浏览的 API 路由地图入口。"""

from .extract import scan_routes
from .render import (
    render_html,
    render_markdown,
    render_terminal,
)

__all__ = ["render_html", "render_markdown", "render_terminal", "scan_routes"]
