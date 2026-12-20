# Round 2 核验材料

本目录补充 `326af1d`（`feat: 新增按模块导出的局部 Mermaid 依赖图`）的提交审查材料；Round 2 只增加核验材料，不改写实现。

## 提交差异与既有测试

- `commit-326af1d.patch` 是 `git show --format=fuller --binary --no-ext-diff HEAD` 的逐字归档，包含 `326af1d` 的完整提交差异：工作流、README、实现、测试和冒烟脚本。
- 核对命令：`git diff --name-status HEAD^ HEAD -- tests`；结果只有 `A tests/test_focused_map.py`，没有既有测试文件被修改或删除。CI 收集并通过 298 项测试，其中新增文件 11 项，其余既有测试保持在同一完整运行中。
- CI 逐条按 `.github/workflows/ci.yml` 执行；完整命令及输出见 `ci-full.log`。结果：`298 passed in 278.88s`，所有冒烟、Ruff 检查、格式检查和 wheel/sdist 构建均通过。

## 已安装 CLI 冒烟

- 从 CI 构建的 `dist/codebase_atlas-1.0.0-py3-none-any.whl` 安装到仓库外的独立 Python 3.12 虚拟环境；安装命令与安装后 `focused-map --help` 见 `installed-cli-install-and-help.log`，帮助文本另存于 `installed-cli-help.txt`。
- 冒烟明确调用该环境的 `bin/atlas`，未使用 `PYTHONPATH` 或 `python -m`。完整终端结果见 `installed-cli-smoke.log`；所有 CLI 子命令的退出码、stdout 和 stderr 见 `installed-cli-artifacts/commands.log`。
- 冒烟先扫描临时 Git 项目，移走源码后再对既有索引查询；逐份检查实际 Markdown/Mermaid 的节点集合、边集合、边方向、唯一性和模块路径，且检查索引及源码未被查询修改。生成的 Markdown 和独立 `.mmd` 均保留在 `installed-cli-artifacts/`。

## 节点与连线断言

边均按源码静态依赖方向 `依赖方 → 被依赖方` 列出。下列是安装后 CLI 实际输出并由冒烟脚本逐项精确断言的集合：

| 方向 / 中心 / 层数 | 预期节点 | 预期有向边 |
| --- | --- | --- |
| dependencies / `app.center` / 0 | `app.center` | 无 |
| dependencies / `app.center` / 1 | `app.center`, `app.branch`, `app.cycle_a`, `app.one.common` | `app.center → app.branch`; `app.center → app.cycle_a`; `app.center → app.one.common` |
| dependencies / `app.center` / 2 | 上述节点 + `app.middle`, `app.cycle_b` | 上述三边 + `app.branch → app.middle`; `app.cycle_a → app.cycle_b`; `app.cycle_b → app.cycle_a` |
| dependents / `app.leaf` / 0 | `app.leaf` | 无 |
| dependents / `app.leaf` / 1 | `app.leaf`, `app.middle` | `app.middle → app.leaf` |
| dependents / `app.leaf` / 2 | 上述节点 + `app.branch` | `app.branch → app.middle`; `app.middle → app.leaf` |
| dependents / `app.leaf` / 3 | 上述节点 + `app.center` | `app.center → app.branch`; `app.branch → app.middle`; `app.middle → app.leaf` |

额外覆盖：

- 循环：`app.cycle_a` 与 `app.cycle_b` 在深度 12 仍各出现一次，双向边均保留。
- 孤立模块：`app.isolated` 的 dependencies 和 dependents 查询均只有自身节点、没有边，并显示空邻居提示。
- 同名模块：`app/one/common.py` 精确选择 `app.one.common`（Mermaid ID `n9`）；`app/two/common.py` 精确选择 `app.two.common`（ID `n11`），二者不会因同名 `common.py` 混淆。裸名 `common.py` 则按预期报告歧义。
- 诊断与稳定性：缺失模块和负层数按预期失败并给出中文诊断；模块 ID 与路径选择得到相同图；重复查询的 ID 和 Markdown 完全一致。

## 文档与帮助

- 本次 README 对应内容：`readme-section.md`。
- 提交时 CLI 帮助：`cli-help.txt`；独立安装后帮助：`installed-cli-help.txt`。
- 完整工作流结果：`ci-full.log`；完整安装后 CLI 运行记录：`installed-cli-smoke.log` 与 `installed-cli-artifacts/commands.log`。
- 脱敏/密钥核验：对本目录全部证据执行 `gitleaks detect --no-git --redact`，结果为 `no leaks found`、退出码 0；记录见 `secret-check.log`。
