# 架构概览示例

`project/` 是一个小型 FastAPI 商品目录服务，包含启动入口、HTTP 路由、服务模块和声明的第三方依赖。

在仓库根目录生成可离线浏览的概览：

```sh
python examples/architecture_report/smoke.py
```

脚本通过真实 Atlas CLI 生成临时 HTML，并检查语言、框架、依赖、入口文件和精确源码链接。
