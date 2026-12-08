# FastAPI 接口地图示例

这个原创示例把健康检查、商品目录、订单与动态预览拆成多个文件。扫描只读取源码，不导入 FastAPI，也不启动服务。

从仓库根目录运行：

```sh
atlas routes examples/route_map --html .atlas/route-map.html
atlas routes examples/route_map --method GET --search orders
atlas routes examples/route_map --format json
```

直接打开 `.atlas/route-map.html`，按路径、方法、分组、标签或函数搜索，点击 `read_order` 的源码链接，应定位到 `route_demo/routers/orders.py:7`。报告包含源码，可离线浏览。

| 方法 | 静态解析的完整路径 | 处理函数 |
| --- | --- | --- |
| GET | `/health` | `health` |
| GET | `/v1/api/catalog` | `list_catalog` |
| GET | `/v1/api/shop/orders/{order_id}` | `read_order` |
| POST、PUT | `/v1/api/shop/orders` | `save_order` |

订单接口的前缀来自两层 `include_router` 与两个 `APIRouter(prefix=...)`。其可见标签包括“公开接口、业务、商店、订单”，再加处理函数自己的“详情”或“写入”。

`preview` 的装饰器用 `os.getenv` 生成路径，扫描应把它列为“待确认”，不推测完整地址。服务默认将它注册为 `/internal/preview/latest`；修改环境变量会改变实际地址。

## 启动与真实核对

示例运行依赖与 Atlas 本身分开。把虚拟环境放在临时目录中：

```sh
python3 -m venv "${TMPDIR:-/tmp}/venv"
"${TMPDIR:-/tmp}/venv/bin/pip" install -e . -r examples/route_map/requirements.txt
"${TMPDIR:-/tmp}/venv/bin/python" examples/route_map/smoke.py
```

冒烟脚本执行真实 CLI、生成临时 HTML、检查源码行号，然后启动临时端口的示例服务。它会将所有静态接口的方法、路径和标签与真实 OpenAPI 对照，并请求一个嵌套订单接口和动态预览接口，完成后自动停止服务。

也可以手动启动，打开 `/docs` 查看：

```sh
"${TMPDIR:-/tmp}/venv/bin/python" -m uvicorn route_demo.main:app --app-dir examples/route_map --host 127.0.0.1 --port 8124
```
