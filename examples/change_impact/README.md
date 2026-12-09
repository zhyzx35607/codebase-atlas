# Git 改动影响示例

这个示例创建一个真实的本地 Git 仓库：`main` 分支定义折扣函数并由结账模块调用，`feature` 分支调整折扣比例。Atlas 比较两个提交后，会报告变更函数、直接调用者、所属模块和源码行号。

在仓库根目录运行：

```sh
export TMPDIR="$PWD/.tmp"
export UV_PROJECT_ENVIRONMENT="$TMPDIR/venv"
uv sync --dev
sh examples/change_impact/setup_git.sh
uv run atlas change-impact \
  --repo examples/change_impact/repository \
  --base main --head feature \
  --html .tmp/change-impact.html
```

终端报告应列出 `shop.pricing.calculate_discount` 和它的直接调用者 `shop.checkout.build_invoice`，并汇总 `shop.pricing`、`shop.checkout` 两个模块。打开 `.tmp/change-impact.html` 可点击调用位置，查看对应源码摘录及准确的文件行号。

运行端到端冒烟脚本，可验证真实 Git 提交差异、CLI 终端报告和 HTML 源码定位：

```sh
TMPDIR="$PWD/.tmp" UV_PROJECT_ENVIRONMENT="$PWD/.tmp/venv" uv run python examples/change_impact/smoke.py
```

`setup_git.sh` 默认在 `examples/change_impact/repository/` 创建仓库；如要指定其他目录，可将路径作为脚本参数。若默认示例仓库已存在，请先删除该生成目录，再重新初始化。
