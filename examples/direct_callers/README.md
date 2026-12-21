# 直接调用者示例

`project/direct_caller_demo/` 演示 `direct_caller_demo.pricing.target` 的直接调用关系：同模块调用、函数导入别名和模块别名会命中；其他模块的同名函数、被参数遮蔽的导入、星号导入以及注释／字符串中的调用文本不会混入结果。目标函数还包含一个动态回调，用于说明静态分析的边界。

从仓库根目录运行安装版 CLI 端到端冒烟检查：

```sh
uv run python scripts/smoke_atlas_direct_callers.py
```

也可以先安装项目，再直接查询示例项目：

```sh
uv run atlas direct-callers examples/direct_callers/project --symbol direct_caller_demo.pricing.target
```

查询只展开一层直接调用者。动态回调会作为未解析调用单独显示，不会被误报为静态调用者。
