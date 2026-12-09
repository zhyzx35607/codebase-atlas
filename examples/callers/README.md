# 函数调用者示例

这个小项目演示如何从一个 Python 函数向上追踪调用者。查询 `sample_store.pricing.calculate_discount` 时，可找到通过导入别名调用它的结账函数，并继续展开订单服务和应用入口。报表模块也定义了同名函数，但它与订单定价函数是不同的目标。`callbacks.invoke` 展示了无法静态确定目标的动态回调；单独查询这个函数时，终端和 HTML 报告会在“动态或未解析调用”中明确标出该回调，它不会被当作已确认的调用边。

从仓库根目录将项目安装到临时环境，再运行真实 CLI 冒烟脚本：

```sh
export UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv"
uv sync
UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv" uv run python examples/callers/smoke.py
```

示例源码位于 `project/sample_store/`。手动查看调用链和离线 HTML 报告：

```sh
UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv" uv run atlas callers examples/callers/project --symbol sample_store.pricing.calculate_discount --depth 3
UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv" uv run atlas callers examples/callers/project --file sample_store/pricing.py --line 4 --depth 3 --html /tmp/callers.html
UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv" uv run atlas callers examples/callers/project --symbol sample_store.callbacks.invoke
```

这个示例项目也可以直接运行，入口会通过三层跨文件调用计算并打印订单金额：

```sh
cd examples/callers/project
python -m sample_store
# 900
```

点击报告中的调用位置按钮，可在侧栏查看对应的调用语句和精确文件行号；侧栏链接可打开本机源码文件。
