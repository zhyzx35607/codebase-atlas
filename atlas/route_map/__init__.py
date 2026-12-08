"""无需导入业务代码的 FastAPI 接口地图。"""

from .extract import scan_routes

__all__ = ["scan_routes"]
