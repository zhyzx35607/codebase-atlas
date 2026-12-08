# 符号调用示例

这个小项目演示静态调用查询的常见边界：跨文件显式导入（含别名）、同文件调用、递归、同名函数，以及无法静态确定的回调调用。源码不会在查询时执行或修改。

从仓库根目录运行真实 CLI 冒烟检查：

```sh
python examples/symbol_calls/smoke.py
```

示例项目位于 `project/sample_app/`。其中 `billing.calculate_total` 与 `reporting.calculate_total` 同名，但调用者和被调用者应始终指向各自模块；`app.main` 通过导入别名调用两者。
