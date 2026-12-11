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

## 浏览器复核记录（2026-12-11）

使用仓库示例订单服务生成页面，并在 Chromium 中以 `file://` 离线打开。浏览器自动化依赖安装在临时目录，不属于项目依赖；设置 `BROWSER_EXECUTABLE_PATH` 为本机 Chromium headless shell 的可执行文件：

```sh
npm install --prefix .tmp/api-route-map-round2/browser --cache .tmp/api-route-map-round2/npm-cache --no-audit --no-fund --save false playwright
python3 -m atlas routes examples/route_map/route_demo --format json --html .tmp/api-route-map-round2/routes.html
NODE_PATH=.tmp/api-route-map-round2/browser/node_modules \
  BROWSER_EXECUTABLE_PATH=/path/to/chrome-headless-shell \
  node examples/route_map/browser_smoke.cjs .tmp/api-route-map-round2/routes.html examples/route_map/evidence/round2
```

本次在 Chromium `159.0.8154.6` 实测通过：路径搜索 `/shop/orders` 显示 `read_order` 和 `save_order`，输入 `POST` 并选中 POST 方法后只显示 `save_order`；点击 `routers/orders.py:7` 会展开源码、滚动并高亮 `def read_order(order_id: int):`。页面没有控制台错误、脚本异常或外部网络请求，窄屏宽度为 390px 时没有横向溢出。详细断言保存在 [`browser-checks.json`](evidence/round2/browser-checks.json)，页面截图为 [`path-search.png`](evidence/round2/path-search.png)、[`method-filter.png`](evidence/round2/method-filter.png) 和 [`source-line.png`](evidence/round2/source-line.png)。

独立 uv 缓存的依赖重试及测试记录：

```sh
UV_PROJECT_ENVIRONMENT=.tmp/api-route-map-round2/venv-retry UV_CACHE_DIR=.tmp/api-route-map-round2/uv-cache-retry UV_HTTP_TIMEOUT=120 uv sync --frozen --dev --python 3.11
.tmp/api-route-map-round2/venv-retry/bin/python -m pytest -q tests/test_api_route_map_cli.py tests/test_route_map.py tests/test_route_map_extract.py
python3 -m pytest -q tests/test_api_route_map_cli.py tests/test_route_map.py tests/test_route_map_extract.py
```

独立缓存重试约 9 分钟内反复下载 `pygments` 和 `ruff` 而没有进展，人工中止（退出码 130）；因此 retry 虚拟环境中的 pytest 未能启动（缺少 pytest）。使用系统 Python 的相同路由测试通过，结果为 `8 passed in 15.58s`。更早的默认 30 秒超时尝试记录在临时日志 `.tmp/api-route-map-round2/uv-sync.log`，没有为依赖下载故障增加业务代码。
