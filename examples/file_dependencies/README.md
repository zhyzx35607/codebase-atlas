# 单文件依赖关系示例

这个合成项目展示 `atlas file-deps PROJECT FILE` 如何分别列出目标文件的直接项目内依赖，以及直接导入目标文件的项目内文件。结果是静态关系，不表示运行时执行顺序或传递影响。

在仓库根目录运行以下命令：

```sh
uv run atlas file-deps examples/file_dependencies/project python_shop/orders/checkout.py
uv run atlas file-deps examples/file_dependencies/project python_shop/products/catalog.py
uv run atlas file-deps examples/file_dependencies/project python_shop/reports/catalog.py
uv run atlas file-deps examples/file_dependencies/project rust_shop/src/orders/checkout.rs
uv run atlas file-deps examples/file_dependencies/project rust_shop/src/inventory/catalog.rs
uv run atlas file-deps examples/file_dependencies/project python_shop/standalone.py
uv run atlas file-deps examples/file_dependencies/project rust_shop/src/independent.rs
```

示例涵盖以下情况：

- `python_shop/orders/checkout.py` 跨目录导入 `python_shop/products/catalog.py`，后者再导入 `python_shop/shared/currency.py`。
- `python_shop/products/catalog.py` 与 `python_shop/reports/catalog.py` 同名但位于不同目录；查询时使用相对于项目根目录的完整文件路径。
- Rust 的 `rust_shop/src/orders/checkout.rs` 跨目录导入 `rust_shop/src/inventory/catalog.rs`，后者再导入 `rust_shop/src/support/money.rs`。Rust 中也有另一个 `reports/catalog.rs`。
- `python_shop/standalone.py` 和 `rust_shop/src/independent.rs` 都没有项目内直接依赖或依赖者。

项目内关系限于静态解析能够确认的直接导入。外部包、动态导入和 Rust 宏展开不包含在结果中；该视图不等同于运行时影响分析。示例有意把 Python 和 Rust 放在各自目录中，不表示跨语言依赖。

输出中的“直接依赖”与“被依赖”分别表示目标文件导入的文件和导入目标文件的文件；关系行附带模块标识、项目相对路径、语言及导入行号。没有可静态确认关系时，两节都会显示空结果。
