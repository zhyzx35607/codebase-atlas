# 多文件 FastAPI 接口地图示例

本目录包含两个独立的 FastAPI 服务：顶层的书架服务和 `route_demo/` 中的订单服务。它们都包含跨文件路由、嵌套路径前缀、继承标签、多个请求方法和动态路径。扫描过程只读取 Python 源码，不需要安装 FastAPI，也不会启动服务。

从仓库根目录扫描并生成离线报告：

```sh
atlas routes examples/route_map --html .atlas/route-map.html
atlas routes examples/route_map --format json
```

以上命令扫描两个应用；它们各自的 `/health` 路由会分别保留源码位置。只查看订单服务时，可扫描 `examples/route_map/route_demo`。

打开 `.atlas/route-map.html`，搜索 `商品`、`POST` 或 `get_product`。选择源码链接后，报告会定位并高亮处理函数所在行；离线报告中已经包含源码，无需额外启动 Atlas 服务。

`main.py` 中的 `/api`、`api.py` 中的 `/v1` 和 `/catalog`、`products.py` 中的 `/products` 会合并成 `/api/v1/catalog/products`。商品接口会同时显示这些挂载层级的标签。`diagnostic_path()` 需要执行才能求值，扫描器必须将它列为待确认，不能把返回值猜成接口地址。

要和真实服务核对，先在临时环境安装示例依赖：

```sh
python3 -m venv "${TMPDIR:-/tmp}/venv"
"${TMPDIR:-/tmp}/venv/bin/pip" install -e . -r examples/route_map/requirements.txt
"${TMPDIR:-/tmp}/venv/bin/python" scripts/smoke_route_map.py
"${TMPDIR:-/tmp}/venv/bin/python" examples/route_map/smoke.py
```

两个冒烟脚本分别核对书架服务和订单服务，实际运行 `atlas routes`、启动对应服务、对照 OpenAPI 的路径、请求方法和标签，并在结束时停止服务。书架服务冒烟还会验证整个目录的路由源码行；订单服务冒烟会验证离线 HTML 中的源码链接。手动启动书架服务可使用：

```sh
"${TMPDIR:-/tmp}/venv/bin/python" -m uvicorn examples.route_map.main:app --host localhost --port 8104
```

浏览 `http://localhost:8104/docs`，或请求 `/health`、`/api/v1/catalog/products/1`。运行时还存在 `/diagnostics`，它正是静态报告中的动态路径待确认项。

## 烟测记录（2026-12-10）

以多文件 FastAPI 订单服务 `route_demo` 作为真实目标运行 CLI，并生成离线页面：

```sh
python3 -m atlas routes examples/route_map/route_demo --format json --html .tmp/api-route-map.html
python3 examples/route_map/smoke.py
python3 -m pytest -q tests/test_route_map.py tests/test_route_map_extract.py
```

使用 Chromium 打开生成的 `file://` 页面后，确认 5 条路由均显示方法、路径、处理函数及源码文件行号；搜索 `read_order` 只显示该路由，方法筛选 `POST` 只显示 `save_order`。点击 `routers/orders.py:7` 会展开源码并定位到 `def read_order`，页面没有发出网络请求。运行时 OpenAPI 对照通过：4 条静态路由、5 组方法和路径匹配，动态预览路由被标记为待确认。路由相关测试结果为 `5 passed`。
