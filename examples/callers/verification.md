# 调用者功能验证摘要

冒烟脚本使用已安装的 `atlas` 命令检查示例项目中的直接调用、两层上游调用、行号选择、同名函数隔离和离线 HTML 源码位置。运行方法见本目录的 `README.md`。

本仓库真实函数查询命令：

```sh
atlas callers atlas --file symbol_calls/__init__.py --line 234 --depth 2
```

查询选中 `symbol_calls._edge_text`，发现两个第 1 层调用点，均来自 `symbol_calls.render_text`：

```text
__init__.py:252  _edge_text(edge, "incoming")
__init__.py:256  _edge_text(edge, "outgoing")
```

离线报告交互检查使用 Node 执行报告自身的点击处理器，并注入最小 DOM：点击 `sample_store/checkout.py:8` 后，侧栏显示相同文件行号和 `discount_for_order(subtotal, rate)` 调用语句，源码链接与报告数据一致。当前验证环境没有可用浏览器，因此未覆盖浏览器实际渲染及 `file://` 链接在编辑器中的行定位行为。
