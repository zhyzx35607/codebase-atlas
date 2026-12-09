# 源码阅读路线示例

本例用一个小型图书馆项目演示如何把类、函数和文件行范围排成新人可跟读的路线。命令会把路线 JSON 保存在项目的 `reading_tours/` 目录，便于和源码一起提交、评审和维护。

在仓库根目录运行：

```sh
uv run atlas tour create examples/reading_tours/project project-entry
uv run atlas tour add examples/reading_tours/project project-entry --symbol Library --explanation '先看核心类：它保存书名，并负责按关键词筛选。'
uv run atlas tour add examples/reading_tours/project project-entry --symbol load_library --explanation '再看数据入口：它读取文本文件并构造 Library。'
uv run atlas tour add examples/reading_tours/project project-entry --file reading_app.py --start 21 --end 25 --explanation '最后从程序入口跟踪调用顺序，观察前两步如何串起来。'
uv run atlas tour list examples/reading_tours/project project-entry
uv run atlas tour export examples/reading_tours/project project-entry
```

最后一步引用 `reading_app.py` 的 `main` 函数区域（第 21 至 25 行）。默认导出到 `project/reading_tours/project-entry.html`，可直接在浏览器打开。源码路线无需在线服务；若所选源码位置后来发生变化，重新导出时会把该步骤标为需要维护，不会拿附近的新代码冒充原摘录。

可以用 `atlas tour move` 调整顺序，用 `atlas tour edit` 修改讲解，用 `atlas tour remove` 删除步骤；这些修改都会写回路线 JSON。完整操作方式可运行 `uv run atlas tour --help` 及各子命令的 `--help`。
