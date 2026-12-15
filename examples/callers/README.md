# 函数调用者示例

这个小项目演示如何从一个 Python 函数向上追踪调用者。查询 `sample_store.pricing.calculate_discount` 时，可找到通过导入别名调用它的结账函数，并继续展开订单服务和应用入口。报表模块也定义了同名函数，但它与订单定价函数是不同的目标。`callbacks.invoke` 展示了无法静态确定目标的动态回调；单独查询这个函数时，终端和 HTML 报告会在“动态或未解析调用”中明确标出该回调，它不会被当作已确认的调用边。

从仓库根目录将项目安装到临时环境，再运行真实 CLI 冒烟脚本：

```sh
export TMPDIR="${TMPDIR:-/tmp}"
export UV_PROJECT_ENVIRONMENT="$TMPDIR/venv"
export UV_CACHE_DIR="$TMPDIR/uv-cache"
uv sync
uv run python examples/callers/smoke.py
```

示例源码位于 `project/sample_store/`。先生成索引，再用索引目录查询三层调用链。第二条查询命令也展示了直接指定 `index.json` 的方式：

```sh
CALLERS_ATLAS="$TMPDIR/callers-atlas"
uv run atlas scan examples/callers/project --out "$CALLERS_ATLAS"
uv run atlas callers examples/callers/project --atlas "$CALLERS_ATLAS" --symbol sample_store.pricing.calculate_discount --depth 3
uv run atlas callers examples/callers/project --atlas "$CALLERS_ATLAS/index.json" --file sample_store/pricing.py --line 4 --depth 3 --html "$TMPDIR/callers.html"
uv run atlas callers examples/callers/project --atlas "$CALLERS_ATLAS" --symbol sample_store.callbacks.invoke
```

查询 `sample_store.callbacks.invoke` 时，终端会输出“未发现可静态解析的调用者。”，并在动态或未解析调用部分标出 `callback(subtotal)`。打开 `$TMPDIR/callers.html` 可点击调用位置，在侧栏查看调用语句和精确源码行号。这个示例项目也可以直接运行，入口会通过三层跨文件调用计算并打印订单金额：

```sh
cd examples/callers/project
python -m sample_store
# 900
```

点击报告中的调用位置按钮，可在侧栏查看对应的调用语句和精确文件行号；侧栏链接可打开本机源码文件。
