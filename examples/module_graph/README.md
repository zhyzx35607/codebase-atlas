# 模块依赖图示例

这个小型合成 Python 项目演示如何使用 `atlas dependency-map` 生成模块依赖图，包含跨模块导入、一个完全独立的模块，以及一个故意写有语法错误的源文件。示例仅使用通用名称和占位数据。

在仓库根目录运行以下命令，可用真实 CLI 重新生成已提交的 Mermaid 图：

```sh
uv run atlas dependency-map examples/module_graph/sample_project \
  --format mermaid \
  --out examples/module_graph/dependency-map.mmd
```

可在支持 Mermaid 的编辑器或查看器中打开 [`dependency-map.mmd`](dependency-map.mmd)。箭头从导入方指向已解析的项目内依赖，表示静态关系，而非运行时执行顺序。

示例展示了三种情况：

- `sample_app/app.py`、`catalog.py` 和 `checkout.py` 通过 `inventory.py`、`pricing.py` 构成一组跨模块依赖。
- `sample_app/standalone.py` 没有导入，也未被其他示例模块导入，因此是一个断开的独立模块。
- `sample_app/parse_failure.py` 故意包含无效 Python 语法。CLI 仍会在图中生成该模块节点，并在标准错误中输出“依赖图未完整分析”诊断；诊断详情不会显示在 Mermaid 图中，可查看该源文件确认故意设置的语法错误。

这个示例规模很小，适合了解图的结构，不用于评估生产环境架构。
