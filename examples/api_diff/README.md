# API 版本差异示例

这个示例会生成一个独立的 Git 仓库，包含三个带中文提交说明的版本。`v1` 到 `v3` 同时展示新增、删除和签名变化的公开接口，并保留中间版本 `v2` 供逐次审阅。

在项目根目录运行：

```sh
sh examples/api_diff/setup_git.sh
python -m atlas api-diff v1 v3 --repo examples/api_diff/repository
```

该比较应报告 13 项变化，并为符号提供文件位置和源码链接：

| 类型 | 符号 | 变化 |
| --- | --- | --- |
| 新增 | `estimate_tax`、`DiscountPolicy` | 增加税额估算函数和折扣策略类 |
| 新增 | `ShippingQuote` 及其方法 | 增加配送报价类、构造方法和 `total` 方法 |
| 删除 | `legacy_total` | 移除旧版总价函数 |
| 删除 | `LegacyCart` 及其方法 | 移除旧版购物车类、构造方法和 `add_price` 方法 |
| 签名变化 | `lookup_product` | 增加仅限关键字参数 `locale` |
| 签名变化 | `PriceQuote` | 增加基类 `DiscountPolicy` |
| 签名变化 | `PriceQuote.__init__`、`PriceQuote.total` | 分别增加 `discount_cents` 参数 |

也可以比较相邻版本，例如：

```sh
python -m atlas api-diff v1 v2 --repo examples/api_diff/repository
```

初始化脚本默认在 `examples/api_diff/repository/` 创建仓库。重新生成前，请先删除该目录。
