# 第二轮审查补证

复核日期：2026-12-19。

## 安装后首次使用验收

完整逐命令输出保存在 `.artifacts/installed-cli-first-use-acceptance.log`，包装器命令为 `uv run python scripts/smoke_installed_cli_first_use.py`，包装器退出码为 `0`。脚本逐条记录执行命令、子命令退出码及摘要；所有子命令退出码均为 `0`。

- 构建命令：`uv build --out-dir '/data/factory-tmp/auto-20280204-atlas-installed-cli-first-use/atlas-installed-cli-first-use-8_55ayo1/分发包'`，退出码 `0`，生成 sdist 和 wheel。
- 创建隔离环境：`/data/factory-workspaces/auto-20280204-atlas-installed-cli-first-use/.venv/bin/python -m venv /data/factory-tmp/auto-20280204-atlas-installed-cli-first-use/atlas-installed-cli-first-use-8_55ayo1/venv`，退出码 `0`。
- 安装命令：`/data/factory-tmp/auto-20280204-atlas-installed-cli-first-use/atlas-installed-cli-first-use-8_55ayo1/venv/bin/python -m pip install --disable-pip-version-check --no-input --no-cache-dir '/data/factory-tmp/auto-20280204-atlas-installed-cli-first-use/atlas-installed-cli-first-use-8_55ayo1/分发包/codebase_atlas-1.0.0-py3-none-any.whl'`，退出码 `0`，输出 `Successfully installed codebase-atlas-1.0.0`。
- 安装后的正式入口：`/data/factory-tmp/auto-20280204-atlas-installed-cli-first-use/atlas-installed-cli-first-use-8_55ayo1/venv/bin/atlas`。`atlas --help`、`module-guide --help` 和 `change-impact-query --help` 均退出 `0`；总帮助输出列出 74 行命令信息。
- 工作目录位于源码目录外：`/data/factory-tmp/auto-20280204-atlas-installed-cli-first-use/atlas-installed-cli-first-use-8_55ayo1`；验收子进程未设置 `PYTHONPATH`。
- 目标源码目录为 `/data/factory-tmp/auto-20280204-atlas-installed-cli-first-use/atlas-installed-cli-first-use-8_55ayo1/示例 项目`，同时含中文和空格。
- `module-guide` 生成并核对 `reports/模块导览.md`，退出码 `0`；内容含项目标题、`shop.orders` 模块说明、`shop/orders/service.py` 与 `main.py:1`。
- `scan` 对样例项目建立索引，退出码 `0`，索引含 7 个模块和 5 个符号。`change-module-impact` 生成并核对 `reports/商品文件模块影响.md`，退出码 `0`；真实依赖路径为 `shop.api → shop.orders.service → shop.repository`，且未包含无关模块 `shop.unrelated`。
- `change-impact-query` 生成并核对 `reports/商品文件影响查询.md`，退出码 `0`；终端输出与落盘 Markdown 均核实影响路径 `shop.repository.py → shop.orders.service.find_order_item → shop.api`。

## CI 日志核查

本地复验逐命令记录在 `.artifacts/local-ci-round2.log`。先直接运行 `uv sync --dev` 时，因当前环境连接 `https://pypi.org/simple` 被拒绝而退出 `2`；随后仅通过 `UV_INDEX_URL=https://mirrors.aliyun.com/pypi/simple` 适配网络，仍按 `.github/workflows/ci.yml` 原命令运行 `uv sync --dev` 及其余工作流步骤。同步与全部步骤退出码为 `0`：`uv run pytest` 为 `267 passed`，所有 CI 烟测、`ruff check`、`ruff format --check` 和 `uv build` 均通过，记录汇总 `LOCAL_CI_SEQUENCE_EXIT_CODE=0`。

最近一次已保存的 CI 失败日志为 `.artifacts/ci-failure-run-49353545758-job-151881062640.log`（2026-12-14）。日志显示 `uv sync --dev` 成功，`uv run pytest` 结果为 `1 failed, 84 passed`；唯一失败在 `tests/test_file_history_cli.py:101`，Git 返回时间戳 `2024-02-03T12:30:00Z`，断言期待 `2024-02-03T12:30:00+00:00`。作业清理阶段另有 `.worker21-clone` 未在 `.gitmodules` 配置 URL 的警告。这些日志没有显示依赖解析/安装失败，均不能复现或证明锁文件变更是必要修复。

## `uv.lock` 处理

`d41bac1` 中的锁文件差异将包索引和下载地址从 PyPI 改成阿里云镜像，并改变部分锁文件元数据；未发现该差异与安装验收或最近 CI 失败之间的因果证据。镜像仅用于当前环境联网复验，不应固化为依赖锁定变更。因此本轮将 `uv.lock` 恢复为基线 `c1f7308` 的内容；最终相对基线不保留此项改动。

## 子目录改动影响查询实跑

复核日期：2026-12-19。完整逐命令及 stdout/stderr 保存在 `.artifacts/subdirectory-impact-installed-cli.log`。运行命令为 `UV_INDEX_URL=https://mirrors.aliyun.com/pypi/simple uv run python scripts/smoke_installed_cli_subdirectory_impact.py`，脚本退出码为 `0`；镜像仅用于本次网络受限环境的构建依赖解析。

- 脚本构建 wheel 并将其安装到隔离虚拟环境，再调用安装生成的 `atlas` CLI；验收进程未设置 `PYTHONPATH`。
- 临时 Git 项目路径为 `/data/factory-tmp/auto-20261219-atlas-subdirectory-impact-usability/atlas-已安装子目录影响-5boes8lv/中文 示例 项目`，包含中文和空格；验收项目 HEAD 为 `6639e9c087a136706adb2bd57171e5a2d432193a`。
- 分别从仓库根目录和两级子目录 `app/深层` 运行 `atlas impact selected --format json`，两次均退出 `0`，均推断到同一 Git 根目录，并准确定位 `selected` 在 `app/core.py:1`、直接调用方 `caller` 在 `app/api.py:3` 及两个受影响文件。
- 每次查询后均验证项目文件树哈希、Git index 哈希、`HEAD`、暂存差异、未暂存差异及 porcelain 状态未变化；所有只读断言通过。

## 2026-12-19 CI 复验

按 `.github/workflows/ci.yml` 顺序执行的完整输出保存在 `.artifacts/local-ci-round2-20261219.log`，汇总为 `LOCAL_CI_SEQUENCE_EXIT_CODE=0`。网络环境无法连接默认 PyPI 索引，因此仅通过 `UV_INDEX_URL=https://mirrors.aliyun.com/pypi/simple` 适配依赖下载；工作流中的命令本身未改。

- `uv sync --dev` 成功；`uv run pytest` 为 `272 passed in 605.12s`。
- 工作流列出的全部冒烟脚本、`uv run ruff check .`、`uv run ruff format --check .`（352 个文件已格式化）和 `uv build` 均退出 `0`。
- 本次新增已安装 CLI 子目录查询脚本另行实跑并保留完整输出，见上一节。
