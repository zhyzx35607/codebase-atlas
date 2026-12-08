# 多文件 FastAPI 接口地图示例

这是一个原创书架服务，包含跨文件路由、四层路径前缀、继承标签、多个请求方法和一个动态路径。扫描过程只读取 Python 源码，不需要安装 FastAPI，也不会启动服务。

从仓库根目录扫描并生成离线报告：

```sh
atlas routes examples/route_map --html .atlas/route-map.html
atlas routes examples/route_map --format json
```

打开 `.atlas/route-map.html`，搜索 `商品`、`POST` 或 `get_product`。选择源码链接后，报告会定位并高亮处理函数所在行；离线报告中已经包含源码，无需额外启动 Atlas 服务。

`main.py` 中的 `/api`、`api.py` 中的 `/v1` 和 `/catalog`、`products.py` 中的 `/products` 会合并成 `/api/v1/catalog/products`。商品接口会同时显示这些挂载层级的标签。`diagnostic_path()` 需要执行才能求值，扫描器必须将它列为待确认，不能把返回值猜成接口地址。

要和真实服务核对，先在临时环境安装示例依赖：

```sh
python3 -m venv "${TMPDIR:-/tmp}/venv"
"${TMPDIR:-/tmp}/venv/bin/pip" install -e . -r examples/route_map/requirements.txt
"${TMPDIR:-/tmp}/venv/bin/python" scripts/smoke_route_map.py
```

冒烟脚本会实际运行 `atlas routes`、启动示例服务、对照 OpenAPI 的路径和请求方法，并在结束时停止服务。手动启动服务可使用：

```sh
"${TMPDIR:-/tmp}/venv/bin/python" -m uvicorn examples.route_map.main:app --host localhost --port 8104
```

浏览 `http://localhost:8104/docs`，或请求 `/health`、`/api/v1/catalog/products/1`。运行时还存在 `/diagnostics`，它正是静态报告中的动态路径待确认项。
