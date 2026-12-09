# Git 演进时间线示例

该示例通过三次简体中文提交演示文件、函数和类的 Git 历史查询。先在仓库根目录运行：

```sh
export TMPDIR="$PWD/.tmp"
export UV_PROJECT_ENVIRONMENT="$TMPDIR/venv"
sh examples/history_view/setup_git.sh
uv run atlas scan examples/history_view/repository --out examples/history_view/repository/.atlas
uv run atlas history view src/catalog.py --repo examples/history_view/repository --atlas examples/history_view/repository/.atlas --html examples/history_view/repository/.atlas/catalog-history.html
uv run atlas history view price_for --repo examples/history_view/repository --atlas examples/history_view/repository/.atlas --html examples/history_view/repository/.atlas/price-for-history.html
uv run atlas history view Catalog --repo examples/history_view/repository --atlas examples/history_view/repository/.atlas --html examples/history_view/repository/.atlas/catalog-class-history.html
```

命令会显示提交时间、作者、提交摘要、差异行数和源码位置，并分别生成文件、函数和类的离线时间线。打开任一 HTML 报告可展开提交差异，跳到当前源码预览或点击链接打开本机源码文件。文件路径会自动识别；有歧义的符号可使用完整限定名或 `--kind symbol`。

可以运行端到端烟测脚本，临时创建 Git 仓库、建立索引、查询文件、函数和类，并检查 HTML 报告内容：

```sh
TMPDIR="$PWD/.tmp" UV_PROJECT_ENVIRONMENT="$PWD/.tmp/venv" uv run python examples/history_view/smoke.py
```

也可以为示例仓库指定另一个输出目录：

```sh
export TMPDIR="$PWD/.tmp"
export UV_PROJECT_ENVIRONMENT="$TMPDIR/venv"
sh examples/history_view/setup_git.sh "$TMPDIR/atlas-history-view"
uv run atlas scan "$TMPDIR/atlas-history-view" --out "$TMPDIR/atlas-history-view/.atlas"
uv run atlas history view price_for --repo "$TMPDIR/atlas-history-view" --atlas "$TMPDIR/atlas-history-view/.atlas" --html "$TMPDIR/atlas-history-view/.atlas/price-for-history.html"
```
