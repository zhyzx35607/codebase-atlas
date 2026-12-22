# Python 与 Rust 符号引用示例

`project/` 是一个精简的混合语言样例：Python 与 Rust 各自定义一个函数，并在另一文件中导入、调用。两个子项目均可独立运行；Atlas 扫描只读取源码，不执行它们。

从仓库根目录运行正式 CLI：

```sh
uv run atlas scan examples/symbol_references/project --out examples/symbol_references/.atlas
uv run atlas symbol-usage total_price --atlas examples/symbol_references/.atlas --output examples/symbol_references/total-price-usage.md
uv run atlas symbol-usage score_items --atlas examples/symbol_references/.atlas --output examples/symbol_references/score-items-usage.md
```

第一条命令建立同时包含 Python、Rust 定义的索引；后两条分别查询唯一的 Python 和 Rust 符号，并将 Markdown 报告写入文件。报告应包含定义位置，以及 `kind` 为 `import` 和 `call` 的引用位置：`total_price` 的定义为 **Python** `python_shop/pricing.py`，由 **Python** `python_shop/checkout.py` 引入并调用；`score_items` 的定义为 **Rust** `rust_shop/src/pricing.rs`，由 **Rust** `rust_shop/src/main.rs` 引入并调用。引用行号以当前源码为准。

可分别运行两个子项目验证样例代码：

```sh
cd examples/symbol_references/project && python -m python_shop
cd examples/symbol_references/project/rust_shop && cargo run
```
