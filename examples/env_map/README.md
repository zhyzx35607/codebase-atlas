# 环境变量清单示例

本目录通过三个 Python 文件演示常见的环境变量读取形式、导入别名、源码默认值和动态变量名。文件只是供静态扫描的示例，不需要安装依赖或运行。

从仓库根目录运行：

```sh
atlas env-map examples/env_map --output .atlas/env-map
```

终端会按变量名列出读取位置。`.atlas/env-map/index.html` 可离线搜索，点击文件与行号可打开对应源码。`env-map.md` 提供同一份 Markdown 清单。动态拼接的租户变量名会列在“待人工确认”中。
