# 模块依赖图示例

这个小型 Python 商店项目展示了模块之间的导入关系：入口模块依赖目录与结账模块，目录模块依赖库存模块，结账模块依赖目录与价格模块。

从仓库根目录运行以下命令，生成可离线打开的 HTML 图：

```sh
uv run atlas dependency-map examples/dependency_map/project --html /tmp/dependency-map.html
```

打开 `/tmp/dependency-map.html` 后，点击模块节点可查看模块依赖和源码位置；使用源码链接可跳转到对应文件及行号。完整命令选项见仓库根目录的 README。
