# 配置读取示例

本目录是给 `config-usage` 使用的最小 Python 项目。源码只会被静态解析，Atlas 不会执行这些文件，也不会读取当前进程环境或 `.env` 文件。

从仓库根目录运行全量清单：

```sh
codebase-atlas config-usage examples/config_usage
```

只查看 `APP_PORT` 的所有读取点：

```sh
codebase-atlas config-usage examples/config_usage --name APP_PORT
```

`APP_PORT` 在 `app.py` 中通过 `os.getenv` 读取，源码默认值为 `8000`。`settings.py` 中也通过 `os.environ.get` 读取，默认值为 `8080`，并通过 `os.environ[...]` 读取一次且没有默认值。`read_runtime_variable` 与 `read_prefixed` 的变量名来自参数或字符串拼接，清单会标记为动态名称，不能把它们误报成确定的配置项。

命令输出包含相对文件路径和行号，便于直接回到源码核对读取方式。即使给命令设置不同的 `APP_PORT` 进程环境值，结果也只来自源码中的字面量，不会随环境变化。
