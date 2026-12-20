# 第二轮验收记录

## 补丁范围

- 完整相关补丁：[`round1-complete.patch`](round1-complete.patch)，对应基线 `b48aa9b` 到提交 `e46bfdb9ca392377bbd505f09c18ef3fe8dc69da`；SHA-256：`4f7a9c7d4fdeb90bbb7d6d6edbb67bdd97e9b25694a4a443ad65e43f9fc69e6e`。
- 与 `git diff --binary b48aa9b e46bfdb9ca392377bbd505f09c18ef3fe8dc69da` 逐字节一致，并通过反向应用检查。相对该基线仅增加 `scripts/smoke_git_change_impact.py` 的 81 行断言；本轮只补齐验收证据，没有复制或重写既有实现，没有修改源码、工作流或削弱任何断言。

## 复用实现与示例

- 提交比较入口：`src/codebase_atlas/cli.py:3505` 调用 `analyze_git_module_change_impact`，`src/codebase_atlas/cli.py:3510` 选择既有文本、JSON、Markdown 渲染器。
- Git 差异、删除路径、目标树索引、模块映射及反向依赖分析：`atlas/module_change_impact/__init__.py:109` 的 `analyze_git`；文本与 Markdown 渲染分别位于 `atlas/module_change_impact/__init__.py:171`、`atlas/module_change_impact/__init__.py:232`。`atlas/change_impact` 是符号改动影响的另一条既有路径，不是本次提交比较入口。
- README 功能说明：`README.md:1383`；可复制示例从 `README.md:1390` 开始，两个正式命令分别位于 `README.md:1417`、`README.md:1418`；端到端冒烟运行命令见 `README.md:1436`。
- 复用既有冒烟的正式入口选择与只读性核对：`scripts/smoke_git_change_impact.py:251`、`scripts/smoke_git_change_impact.py:84`、`scripts/smoke_git_change_impact.py:105`；补丁增加的终端/Markdown 逐章节一致性断言从 `scripts/smoke_git_change_impact.py:161` 开始。

## 正式命令与覆盖

- [`installed-cli-smoke.log`](installed-cli-smoke.log) 记录 `env -u PYTHONPATH -u PYTHONHOME .venv/bin/python scripts/smoke_git_change_impact.py` 的完整脱敏输出和退出码 0。安装元数据确认为 `codebase-atlas==1.0.0`，console entry point 为 `atlas = codebase_atlas.entrypoint:main`；12 次查询实际执行已安装的 `.venv/bin/atlas`，不是源码替身或 `python -m atlas`。
- 变更 `common.py` 映射为 `common`；直接影响为 `service`，间接影响为 `app`，依赖路径为 `app → service → common`，无关模块 `unrelated` 被排除。还验证默认/显式 HEAD、历史目标提交图及无差异报告。
- 删除 `common.py` 后单独列出删除路径，不在目标图中推断已消失模块的影响；`README.md`、`settings.atlas-smoke` 被明确列为未匹配文件。
- 两次通过 `--format markdown --output` 导出 UTF-8 中文 Markdown，读取实际文件后逐项比较终端中的变更文件、匹配模块、直接/间接受影响模块及下游模块；删除场景另核对“已删除文件”章节。日志保留两个导出命令及成功提示，断言内容见完整补丁。
- 夹具包含 `MM`、` M`、未跟踪二进制、空目录和符号链接。12 次 CLI 查询各自比较 HEAD、分支、引用、`status`、索引字节摘要及条目、暂存/未暂存差异、全部工作区路径/模式/内容，并逐次记录只读核对通过。这个不变性断言针对冒烟创建的目标 Git 仓库，不代表本证据目录未产生文件。

## 依赖失败与完整复跑

- [`dependency-first-attempt.log`](dependency-first-attempt.log)：最初依赖准备时访问 PyPI 被拒绝的原始错误；[`dependency-rerun.log`](dependency-rerun.log)：本轮 CI 第 35 条 `uv run python scripts/smoke_git_change_impact.py` 的完整成功输出。
- [`module-dependency-first-attempt.log`](module-dependency-first-attempt.log)：既有 `uv run python scripts/smoke_module_dependency_path.py` 在会话预设缓存缺少 `hatchling>=1.27` 时，隔离 wheel 构建回退访问 PyPI，因连接被拒绝而失败。
- 复跑使用依赖齐全的真实本地 UV 缓存，并设置 `UV_CACHE_DIR=<UV_CACHE> UV_OFFLINE=1`。仅调整运行环境，不改安装方式、不关闭隔离构建、不跳过或削弱断言；同一条既有命令已在完整 CI 中成功。
- [`module-dependency-rerun.log`](module-dependency-rerun.log) 对应 CI 第 16 条原命令；[`module-dependency-rerun.json`](module-dependency-rerun.json) 保存该次执行的完整构建、独立虚拟环境、wheel 安装及正式 CLI 命令、输出与退出码。`status=passed`，13 次命令退出码全部为 0；直接、间接、不可达、循环、反向循环及中文文本输出全部按原断言核对通过。

## CI 与安全检查

- [`ci-workflow.log`](ci-workflow.log) 来自 2026-12-20 本地执行，按 `.github/workflows/ci.yml` 的 `run:` 原字符串及顺序执行全部 38 条命令，并逐条检查退出码；38/38 全绿。`uv sync --dev`、299 项测试、全部既有和新增冒烟、Ruff lint、380 个文件的格式检查及 `uv build` 均通过。
- 统一替换本机工作区、缓存及临时目录为 `<WORKSPACE>`、`<UV_CACHE>`、`<PRESET_UV_CACHE>`、`<PIP_CACHE>`、`<TMPDIR>`、`<TEMP_RUN>`；不截断查询输出，不改结论和退出码。夹具提交哈希保留，用于关联同一次运行，不宣称不同运行的哈希相同。
- 最终补丁一致性、日志覆盖、原始路径残留、秘密扫描及 Git 空白检查结果见 [`security-check.log`](security-check.log)。
