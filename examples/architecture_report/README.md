# 架构概览示例

`project/` 是一个小型 FastAPI 商品目录服务，包含启动入口、HTTP 路由、服务模块和声明的第三方依赖。

在仓库根目录安装锁定的开发依赖、运行 CLI 测试和示例 smoke，并生成可离线浏览的概览：

```sh
uv sync --locked --all-groups
uv run --locked pytest -q tests/test_architecture_report_cli.py
uv run --locked python examples/architecture_report/smoke.py
uv run --locked atlas architecture-report examples/architecture_report/project --html /tmp/architecture-report.html
```

示例 smoke 通过真实 Atlas CLI 生成临时 HTML，并检查语言、框架、依赖、入口文件和精确源码链接。上述命令已成功运行：依赖同步完成，CLI 测试为 `1 passed`，smoke 检查通过；实跑 CLI 输出 `1 种语言，1 个框架，3 项依赖，2 个关键文件`。

生成页面识别出 Python 和 FastAPI，依赖清单列出 `fastapi>=0.100`、`httpx>=0.24`、`uvicorn>=0.23`。入口文件为 `atlas_shop/app.py:1` 和 `main.py:1`；关键文件为 `atlas_shop/routes.py:1` 和 `atlas_shop/services/catalog.py:1`。

已用 Chromium 打开 `/tmp/architecture-report.html` 并实际点击全部 10 个唯一源码链接。每次浏览器导航都落到对应的 `file://` 文件并带有正确的 `#L<n>` 片段；目标文件也都存在对应行：`atlas_shop/app.py` 第 1、3 行，`main.py` 第 1、3 行，`atlas_shop/routes.py` 第 1 行，`atlas_shop/services/catalog.py` 第 1、3 行，以及 `requirements.txt` 第 1、2、3 行。另将视口缩到 20px 点击 `app.py#L3`，确认 Chromium 的纯文本查看器仍停在文件顶部，因此它不会按行号片段滚动；需要跳到行的查看器应使用支持 `#L<n>` 的源码查看器。可在浏览器中打开该 HTML，并点击路径与行号链接复查。
