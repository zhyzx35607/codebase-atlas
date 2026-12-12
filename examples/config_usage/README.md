# 配置读取示例

本目录是给 `config-usage` 使用的最小 Python 项目。源码只会被静态解析，Atlas 不会执行这些文件，也不会读取当前进程环境或 `.env` 文件。

从仓库根目录运行全量清单：

```sh
uv run codebase-atlas config-usage examples/config_usage
```

按名称精确查询，或将全量清单保存为文本：

```sh
uv run codebase-atlas config-usage examples/config_usage --name APP_PORT
uv run codebase-atlas config-usage examples/config_usage --name APP_TIMEOUT
uv run codebase-atlas config-usage examples/config_usage --output report.txt
```

| 默认值状态 | 示例 | 如何理解 |
| --- | --- | --- |
| 字面量 | `app.py:8` 和 `settings.py:8` | `APP_PORT` 在两个位置分别回退到字符串 `'8000'` 和 `'8080'`，没有统一默认值。显式 `None` 也属于字面量。 |
| 未提供默认表达式 | `settings.py:13` | `os.environ["APP_PORT"]` 没有回退参数。 |
| 默认表达式无法静态确认 | `settings.py:23` | `APP_TIMEOUT` 的回退值由调用方传入，扫描不会执行函数来求值。 |

`app.py:13` 的 `name` 和 `settings.py:18` 的 `f'APP_{suffix}'` 只出现在全量清单的动态名称区，不参与按名匹配。更改进程里的 `APP_PORT` 不会改变清单。完整终端输出和隔离验证见[实跑记录](../../VALIDATION.md#config-usage)。
