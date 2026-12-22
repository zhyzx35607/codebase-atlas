# Python 与 Rust 符号查找示例

此示例项目在 `pricing.py` 和 `src/lib.rs` 中都定义了 `calculate_total`，用于演示跨语言定位同名定义。请在仓库根目录运行：

```sh
uv run atlas scan examples/symbol_lookup/project --out .atlas
uv run atlas symbol-query calculate_total --atlas .atlas --kind function --exact
uv run atlas symbol-query calculate_total --atlas .atlas --kind function --exact --format json
```

文本结果会列出每个定义的项目相对路径、行号和语言；JSON 结果在每个 `results` 项中包含 `path`、`line` 和 `language`。查询不存在的名称时，CLI 会显示“没有找到”提示。
