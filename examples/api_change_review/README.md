# Python 与 Rust API 变更审查示例

本目录提供 `before/` 与 `after/` 两组脱敏源码快照，分别覆盖 Python 和 Rust。每种语言都包含新增、删除和签名变化；Rust 快照通过 `src/lib.rs` 的公开模块声明导出 `src/api.rs`。

在项目根目录运行 `api-diff` 前，示例脚本或 smoke 测试可将两组 `src/` 分别复制到临时 Git 仓库，提交为 `before`、`after` 两个版本，再比较这两个版本：

```sh
python -m atlas api-diff before after --repo /path/to/temporary-repository
```

预期会看到 Python 的 `legacy_total` 删除、`estimate_tax` 新增，以及 `get_item`、`ItemQuote` 方法签名变化；Rust 也会报告同类新增、删除和签名变化。该静态报告比较源码声明，不判断行为或运行时兼容性。
