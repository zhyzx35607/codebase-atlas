# Git 工作区模块影响示例

这个原创小型 Git 仓库包含互相依赖的 Python 与 Rust 模块，以及一个与源码无关的说明文件。初始化脚本创建一条基准提交，然后留下两个源码文件和说明文件的未提交修改，演示 `atlas impact --base BASE` 将本地基准与当前工作区进行比较。

从 Codebase Atlas 仓库根目录运行：

```sh
sh examples/git_change_impact/setup_git.sh
atlas impact examples/git_change_impact/repository --base HEAD
```

报告会把 `python_shop/pricing.py` 和 `rust_shop/src/pricing.rs` 映射到静态模块图，并列出依赖这些模块的 checkout 模块。`notes/review.txt` 是无关的非源码改动，应显示为未匹配文件，而不是被当作没有变化。分析读取本地 Git 基准及工作区源码，不要求预建 Atlas 索引；显式提供 `--head REV` 时则比较两个 Git 提交，不包含工作区改动。

此例只验证静态模块关系：不会运行 Python 或编译 Rust，也不会推断动态导入、反射、外部调用或完整测试影响。若要查看无差异结果，将示例工作区恢复到基准，再运行相同命令：

```sh
git -C examples/git_change_impact/repository restore .
atlas impact examples/git_change_impact/repository --base HEAD
```

也可把仓库建到临时目录，以免在示例目录留下生成物：

```sh
DEMO_DIR=$(mktemp -d)
sh examples/git_change_impact/setup_git.sh "$DEMO_DIR/repository"
atlas impact "$DEMO_DIR/repository" --base HEAD
```
