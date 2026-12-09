# Git 演进时间线示例

该示例通过三次简体中文提交演示文件与函数的 Git 历史查询。先在仓库根目录运行：

```sh
sh examples/history_view/setup_git.sh
uv run atlas scan examples/history_view/repository --out examples/history_view/repository/.atlas
uv run atlas history view src/catalog.py --repo examples/history_view/repository --atlas examples/history_view/repository/.atlas --html examples/history_view/repository/.atlas/catalog-history.html
uv run atlas history view price_for --repo examples/history_view/repository --atlas examples/history_view/repository/.atlas --html examples/history_view/repository/.atlas/price-for-history.html
```

命令会显示提交时间、作者、提交摘要和源码位置，并分别生成文件与函数的离线时间线。打开任一 HTML 报告可展开提交差异摘要，点击源码位置可查看当前文件。

可以运行端到端烟测脚本，临时创建 Git 仓库、建立索引、查询文件和函数，并检查 HTML 报告内容：

```sh
uv run python examples/history_view/smoke.py
```

也可以为示例仓库指定另一个输出目录：

```sh
sh examples/history_view/setup_git.sh /tmp/atlas-history-view
uv run atlas scan /tmp/atlas-history-view --out /tmp/atlas-history-view/.atlas
uv run atlas history view price_for --repo /tmp/atlas-history-view --atlas /tmp/atlas-history-view/.atlas --html /tmp/atlas-history-view/.atlas/price-for-history.html
```
