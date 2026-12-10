# Git 模块维护者示例

该示例用一个小型商品与支付项目演示如何按 Git 提交记录查看目录维护者。示例仓库由脚本创建，包含三位中文作者在不同日期提交的中文提交说明。

在仓库根目录运行：

```sh
sh examples/git_ownership/setup_git.sh
uv run atlas git-ownership examples/git_ownership/repository \
  --since 2026-04-12 --until 2026-06-21 \
  --html examples/git_ownership/repository/.atlas/git-ownership.html
```

打开生成的 HTML 报告，可按模块筛选目录，查看近期贡献者、提交数量、最近提交时间及可点击的源码路径。示例历史涵盖 `src/catalog/` 和 `src/payments/`，提交日期分布在 2026 年 4 月至 6 月。日期边界按运行环境的本地时区解析。

运行初始化脚本和 CLI 后，报告应显示仓库共 3 次提交、2 个目录。核对目录汇总与贡献者记录如下：

| 目录 | 目录提交数 | 作者及个人提交数 | 最近提交 |
| --- | ---: | --- | --- |
| `src/catalog` | 2 | 林岚（1）、周航（1） | 2026-05-08 14:15 +08:00，周航 |
| `src/payments` | 2 | 周航（1）、陈澄（1） | 2026-06-21 10:45 +08:00，陈澄 |

目录提交数按每条提交中涉及该目录的文件变更计一次；因此 5 月 8 日同时修改两个目录的提交会分别计入两边。

脚本默认在此目录创建 `repository/`。如需重新生成，请先删除该示例仓库目录，再运行脚本。
