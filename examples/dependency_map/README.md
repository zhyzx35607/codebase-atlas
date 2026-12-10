# 模块依赖图示例

这个小型 Python 商店项目展示了模块之间的导入关系：入口模块依赖目录与结账模块，目录模块依赖库存模块，结账模块依赖目录与价格模块。`dependency-map` 支持 Python 和 Rust 项目，会使用 Atlas 已有索引能力分析可静态解析的项目内导入和调用关系。

从仓库根目录运行以下命令，生成可离线打开的 HTML 图：

```sh
uv run atlas dependency-map examples/dependency_map/project --html .atlas/dependency-map.html
```

打开 `.atlas/dependency-map.html` 后，可按软件包、目录或语言筛选。点击模块节点会高亮它依赖的模块及依赖它的模块，并显示源码、符号和关系数量；源码链接带有对应文件和行号。HTML 可直接离线打开。省略 `--html` 参数时，报告默认生成在项目的 `.atlas/dependency-map.html`。完整命令选项见仓库根目录的 README。
