# 源码阅读路线示例

本例用一个小型图书馆项目演示如何把类、函数和文件行范围排成新人可跟读的路线。命令会把路线 JSON 保存在项目的 `reading_tours/` 目录，便于和源码一起提交、评审和维护。

先在仓库根目录安装依赖：

```sh
uv sync --dev
```

再创建一条新路线并添加三步：核心类 `Library`、数据加载函数 `load_library`，以及 `main` 的文件行范围。仓库中已有 `project-entry` 示例路线，因此这里使用新名称 `first-tour`：

```sh
uv run atlas tour create examples/reading_tours/project first-tour
uv run atlas tour add examples/reading_tours/project first-tour --symbol Library --explanation '先看核心类：它保存书名，并提供检索入口。'
uv run atlas tour add examples/reading_tours/project first-tour --symbol load_library --explanation '再看数据入口：它读取文本文件并构造 Library。'
uv run atlas tour add examples/reading_tours/project first-tour --file reading_app.py --start 21 --end 25 --explanation '最后从程序入口跟踪调用顺序，观察前两步如何串起来。'
uv run atlas tour list examples/reading_tours/project first-tour
uv run atlas tour export examples/reading_tours/project first-tour
```

`--symbol` 用于按符号名添加函数或类；`--file` 必须与 `--start`、`--end` 一起使用，行号从 1 开始且包含首尾行。这里的第 21 至 25 行是 `reading_app.py` 中的 `main` 函数区域。路线 JSON 默认保存到 `examples/reading_tours/project/reading_tours/first-tour.json`，HTML 默认导出到同目录下的 `first-tour.html`，可直接用浏览器离线打开。`create --out` 和 `export --out` 可分别指定 JSON、HTML 的输出路径；相对路径以项目目录为基准，路线参数也可直接使用 JSON 文件路径。

`create` 不会覆盖已有路线；再次体验时，请将所有命令中的 `first-tour` 换为另一个未使用的名称。

## 调整路线与维护失效步骤

路线 JSON 可与源码一起提交。可以用 `atlas tour move` 调整顺序，用 `atlas tour edit` 修改讲解或标题，用 `atlas tour remove` 删除步骤；这些修改都会写回路线 JSON。步骤参数是 `list` 显示的当前序号，从 1 开始，不是 JSON 中的步骤 ID；调整顺序或删除步骤后应重新查看序号。

重新导出时会校验符号位置和源码摘录；文件行范围还会校验周边上下文。若文件缺失、符号移动、摘录内容变化或校验失败，该步骤会显示“需要维护此步骤”，而不会拿附近的新代码冒充原摘录。已有 HTML 是静态快照，源码修改后需重新导出才能看到校验结果。

`edit` 只修改讲解或标题，不会刷新源码位置或校验信息。请先核对当前源码，再删除失效步骤、按当前符号或行范围重新添加，并恢复原顺序。例如，以上三步路线的第 2 步需要更新，且确认仍应指向当前的 `load_library` 时：

```sh
uv run atlas tour list examples/reading_tours/project first-tour
uv run atlas tour remove examples/reading_tours/project first-tour 2
uv run atlas tour add examples/reading_tours/project first-tour --symbol load_library --explanation '读取文本文件中的书名，并构造 Library。'
uv run atlas tour move examples/reading_tours/project first-tour 3 --to 2
uv run atlas tour export examples/reading_tours/project first-tour
```

完整操作方式可运行 `uv run atlas tour --help` 及各子命令的 `--help`。
