# Validation record

## 2026-12-18（UTC）Round 3：本地 Git 改动影响格式修复与完整验收

本轮基于 `a459bd9`，仅修复 `atlas/working_tree_impact/__init__.py` 两处 Ruff 断行，不改变逻辑、测试或 CI 配置。以 Python `3.12.16`、uv `0.13.10` 和已有离线依赖缓存，逐条原样执行 `.github/workflows/ci.yml` 的 28 条命令，全部退出 0：253 项测试、23 项 CLI 冒烟、Ruff（338 个文件格式正确）及构建均通过。

真实临时 Git 仓库验收覆盖暂存与未暂存范围隔离、正式 CLI 建立索引、定义与直接调用源码片段、Markdown 检查清单、无改动、删除、无法解析及不支持文件的范围说明。扫描和查询前后，Git 状态、暂存区条目与 index 原始字节、两类 diff 及全部工作树文件内容的快照一致；没有修改用户内容。环境值隔离、敏感默认值脱敏测试及 secret 扫描也通过。

完整可重放脚本、正式命令、逐条退出码、全部输出和前后快照见 [本轮验收记录](examples/working_tree_impact/verification.md)，不以旧使命或旧 SHA 的记录代替本轮证据。

## 2026-12-16 Round 3：Ruff 修复与索引刷新复核

本轮代码验证对象为 `b7d517e0f18bae94383374937ab6b7265556e116`。CI 指定 Python 3.12 环境（uv `0.13.10`；pytest 环境 Python `3.12.16`）。依赖同步成功后，按 `.github/workflows/ci.yml` 顺序执行：

| 工作流命令 | 结果 |
| --- | --- |
| `uv sync --dev` | 通过 |
| `uv run pytest` | 通过，124 项（99.61 秒） |
| `uv run python scripts/smoke_current_pytest_recovery.py` | 通过，正式 `atlas` CLI 建立索引并定位 `src/recovery.py:1` |
| `uv run python scripts/smoke_symbol_search.py` | 通过，真实 CLI 查询函数、类及无匹配结果 |
| `uv run python scripts/smoke_incremental_index.py` | 通过，真实 Git 工作区增量索引定位 `app.py:1` 的 `helper` |
| `uv run python scripts/smoke_incremental_index_refresh.py` | 通过，真实 CLI 覆盖首次查询、修改后刷新与再次查询、新增、删除、路径范围、JSON 及重复刷新 |
| `uv run ruff check .` | 通过，`All checks passed!` |
| `uv run ruff format --check .` | 通过，284 个文件格式正确 |
| `uv build` | 通过，生成 sdist 与 wheel；由于运行环境无法连接 PyPI，使用已缓存依赖以 `UV_CACHE_DIR=/root/.cache/uv UV_OFFLINE=1` 执行该命令 |

独立的脱敏输出摘要（临时绝对路径归一化为 `[TEMP]`）：

```text
已索引 1 个模块和 1 个符号，索引位置：[TEMP]/.atlas
函数  recover_current_pytest_root_cause  src/recovery.py:1
CLI 冒烟检查通过：recover_current_pytest_root_cause 准确定位到 src/recovery.py:1。
增量索引刷新冒烟通过：真实 CLI 已验证首次查询、修改后刷新与再次查询、新增、删除、路径范围、JSON 查询和重复刷新。
```

测试改动审阅：对比 `origin/main...HEAD`，`tests/test_impact_report_smoke.py` 仅将扫描成功文案断言从英文更新为 CLI 当前使用的简体中文；后续索引内容断言保留。`tests/test_incremental_index_refresh.py` 新增两个符号链接范围测试；本轮 Ruff 提交只调整这两个测试的格式，既有输入与断言均未删减或弱化。

脱敏与 secret 检查：`uv run python scripts/smoke_env_guide.py` 通过；敏感默认值脱敏测试 1 项通过；`gitleaks detect --source . --redact` 扫描 22 个提交且未发现泄漏；`git diff --check` 通过。

P0 / WorkBuddy 放行：本地仓库没有本轮工单编号或外部放行记录，GitHub CLI 当前未认证，匿名 GitHub REST API 查询也返回 HTTP 403；因此本轮状态为**未验证（待外部负责人确认）**，无法提供绑定本轮 SHA 的 P0、WorkBuddy 外部放行证据。不将旧 SHA `5788ea5542258f2160584e4d24c1dc8ce87124d9` 的历史登记移作本轮放行证据。CI 通过不等同于 P0 或 WorkBuddy 工单放行。

## 2026-12-15 Round 3：CI 修复与 P0/WorkBuddy 双单放行

本节按任务反馈中的“P0 单”和“WorkBuddy 单”分别登记同一轮验收证据；两单均绑定修复提交，不将共享结果误记为两次独立执行。仓库上下文未提供外部工单编号。

| 工单 | 被测提交 SHA | 结果 | 执行日期（UTC） |
| --- | --- | --- | --- |
| P0 单 | `5788ea5542258f2160584e4d24c1dc8ce87124d9` | 放行 | 2026-12-15 |
| WorkBuddy 单 | `5788ea5542258f2160584e4d24c1dc8ce87124d9` | 放行 | 2026-12-15 |

修复内容为将 `Callable` 从 `typing` 调整到 `collections.abc`，并应用 Ruff 要求的断行；未删减或弱化任何测试。

本地逐条执行 `.github/workflows/ci.yml` 原命令，结果如下：

| 工作流原命令 | 实际结果 |
| --- | --- |
| `uv sync --dev` | 通过，开发依赖同步完成 |
| `uv run pytest` | 通过，122 项通过（456.52 秒） |
| `uv run python scripts/smoke_current_pytest_recovery.py` | 通过，正式 CLI 定位到 `src/recovery.py:1` |
| `uv run python scripts/smoke_symbol_search.py` | 通过 |
| `uv run python scripts/smoke_incremental_index.py` | 通过，真实 Git 工作区定位到 `app.py:1` 的 `helper` |
| `uv run python scripts/smoke_incremental_index_refresh.py` | 通过，覆盖路径范围、新增、修改、删除、JSON 查询及重复刷新 |
| `uv run ruff check .` | 通过，`All checks passed!` |
| `uv run ruff format --check .` | 通过，284 个文件格式正确 |
| `uv build` | 通过，生成 sdist 与 wheel |

目标功能真实 Git 两提交验收：`uv run python scripts/smoke_git_changed_symbols.py` 通过。临时仓库为 `/data/factory-tmp/auto-20261220-atlas-git-change-symbols/git-changed-symbols-b9v5nae9/shop`，索引位于仓库外；`base=7ca60a621b6c4b48aa973e3427d5b9251ac6a909`、`head=793ad5fb70083c507cd9d946740b11309ad42f32`。验收覆盖 `base → head`、`head → base`、`base = head` 空差异、修改/新增/删除文件、未映射行、CLI 帮助；结束时 `status=''`；`git diff --quiet HEAD --` 通过；`git ls-files -s` SHA256=`7f744bb52e604c18a492e8c2bc46536b75784b9ba343c43af487678b62c46b6c`。

脱敏与 secret 检查均通过：`uv run python scripts/smoke_env_guide.py` 验证环境值隔离；`uv run pytest -q tests/test_api_catalog.py::test_sensitive_defaults_are_redacted_from_catalog_outputs` 为 1 项通过；`gitleaks detect --source . --redact` 扫描 22 个提交且未发现泄漏；`git diff --check` 通过。

## 2026-12-15 Round 2：P0 与 WorkBuddy 全绿复验

本节按任务反馈中的“P0 单”和“WorkBuddy 单”分别登记证据；两单对应同一功能提交和同一次 CI 复验，不将共享结果误记为两次独立执行。仓库上下文未提供外部工单编号。

| 工单 | 被测提交 SHA | 结果 | 执行时间（UTC） |
| --- | --- | --- | --- |
| P0 单 | `1a21a6b67bbeba5e4d41cb9e0c1b1adb43ed7e21` | 全绿 | 2026-12-15 17:44:48–17:46:00 |
| WorkBuddy 单 | `1a21a6b67bbeba5e4d41cb9e0c1b1adb43ed7e21` | 全绿 | 2026-12-15 17:44:48–17:46:00 |

执行环境为 CI 指定的 Python 3.12（实际解析为 CPython 3.12.16，`uv 0.13.10`）。本地逐条执行 `.github/workflows/ci.yml` 中原命令，结果如下：

| 工作流原命令 | UTC 执行时间 | 实际结果 |
| --- | --- | --- |
| `uv sync --dev` | 17:44:48–17:44:50 | 通过，开发依赖同步完成 |
| `uv run pytest` | 17:44:50–17:45:50 | 通过，111 项通过 |
| `uv run python scripts/smoke_current_pytest_recovery.py` | 17:45:50–17:45:51 | 通过，正式 CLI 定位到 `src/recovery.py:1` |
| `uv run python scripts/smoke_symbol_search.py` | 17:45:51–17:45:52 | 通过 |
| `uv run ruff check .` | 17:45:53–17:45:53 | 通过 |
| `uv run ruff format --check .` | 17:45:53–17:45:54 | 通过，278 个文件格式正确 |
| `uv build` | 17:45:54–17:46:00 | 通过，生成 sdist 与 wheel |

调用路径提交及烟测结果：提交 `1a21a6b67bbeba5e4d41cb9e0c1b1adb43ed7e21`（`feat(standalone_products): 查询两个函数之间的调用路径`）的 `uv run pytest` 已包含调用路径测试且全套 111 项通过；另行运行 `uv run pytest -q tests/test_symbol_calls.py`，9 项通过。`uv run python scripts/smoke_symbol_call_path.py` 于 17:46:14–17:46:16 通过，实际核验分支路径、导入别名、源码行号及调用语句。

脱敏与 secret 检查也通过：`uv run python scripts/smoke_env_guide.py`（17:46:18–17:46:19）验证环境值隔离；`uv run pytest -q tests/test_api_catalog.py::test_sensitive_defaults_are_redacted_from_catalog_outputs`（17:46:19–17:46:20）1 项通过；`gitleaks detect --source . --redact`（17:46:43–17:46:45）扫描 21 个提交，未发现泄漏。

## 2026-12-11 文件历史 CLI 实跑记录

使用 `examples/history_view/setup_git.sh` 在 `/tmp/atlas-file-history-cli.NJ6Rge` 创建独立的真实 Git 仓库，并通过已安装的 `atlas` 正式命令查询 `src/catalog.py`。以下命令将 UV 缓存和 Python 环境放在仓库之外。

```sh
sh examples/history_view/setup_git.sh /tmp/atlas-file-history-cli.NJ6Rge
UV_CACHE_DIR=/tmp/atlas-uv-cache UV_PROJECT_ENVIRONMENT=/tmp/atlas-history-cli-runtime-venv uv run --no-dev atlas history file src/catalog.py --repo /tmp/atlas-file-history-cli.NJ6Rge --limit 2 --json
UV_CACHE_DIR=/tmp/atlas-uv-cache UV_PROJECT_ENVIRONMENT=/tmp/atlas-history-cli-runtime-venv uv run --no-dev atlas history file src/catalog.py --repo /tmp/atlas-file-history-cli.NJ6Rge --limit 2 --commit 99e8e26a9d231e6f0c61266d092bf04c45b693fd --json
git -C /tmp/atlas-file-history-cli.NJ6Rge show -U0 --format=fuller 99e8e26a9d231e6f0c61266d092bf04c45b693fd -- src/catalog.py
nl -ba /tmp/atlas-file-history-cli.NJ6Rge/src/catalog.py
```

限条查询返回两条提交记录。最新提交 `99e8e26a9d231e6f0c61266d092bf04c45b693fd` 的作者为 `Atlas 示例`，日期为 `2026-12-11T01:48:40+00:00`，摘要为 `fix: 校验购买数量并调整折扣`，文件列表含 `M src/catalog.py` 和 `src/pricing.py`，该文件差异为新增 4 行。第二条记录 `1bf819867c7c382d0e67a2992ee489ce5162e5b8` 的作者为 `Atlas 示例`，日期为 `2026-12-11T01:48:39+00:00`，摘要为 `feat: 支持批量折扣计算`，文件列表同样包含 `src/catalog.py` 和 `src/pricing.py`，该文件差异为新增 4 行、删除 2 行。

随后将限条查询返回的完整哈希传给 `--commit`。CLI 返回的选中提交元信息与该哈希对应的作者、日期和摘要一致，路径为 `src/catalog.py`，状态为修改，并带有该文件补丁。`git show -U0` 将新增校验定位到 `price_for` 的第 7 至 8 行及 `Catalog.quote` 的第 14 至 15 行，行号输出与提交源码相符。

Checked 2026-12-09 for Round 2 real-repository history-view E2E.

- Reused the existing real Git fixture at `.tmp/mission-history-round2/repository` without cleanup commands. `PYTHONPATH=src python3 -c 'import sys; from codebase_atlas.cli import main; sys.exit(main(sys.argv[1:]))' scan .tmp/mission-history-round2/repository --out .tmp/mission-history-round2/repository/.atlas` indexed 2 modules and 3 symbols.
- Ran `history view src/catalog.py` and `history view price_for` against that index. Both terminal queries returned 3 dated commits and generated `.atlas/catalog-history.html` and `.atlas/price-for-history.html`; the symbol resolved to `src/catalog.py:6`.
- Opened the generated symbol report in headless Chromium 159 through CDP. The page showed all three dated commits. Expanding the first diff opened its `<details>` and showed a non-empty patch. Clicking “跳到当前源码” changed the URL to `#current-source`, scrolled the source section into view, and showed `src/catalog.py:6`.
- Clicking “在本机打开源码” navigated to the correct `file:///.../src/catalog.py#L6` file URL and the browser displayed `def price_for`. Chromium's plain-text file viewer did not honor `#L6` as a line anchor (`scrollY` stayed at 0) and decoded the UTF-8 Chinese string as EUC-JP. The report's built-in jump to its line-numbered current-source preview worked; exact-line positioning in the external file viewer is not established by this check.
- `PYTHONPATH=src python3 -m pytest -q tests/test_history_view.py` passed (4 tests); `ruff check .` and `ruff format --check .` passed.
- `python3 scripts/smoke_env_guide.py` passed its environment-value isolation check, and `PYTHONPATH=src python3 -m pytest -q tests/test_api_catalog.py::test_sensitive_defaults_are_redacted_from_catalog_outputs` passed (1 test), confirming sensitive defaults and credential-bearing URL parts are redacted from generated output.
- `gitleaks protect --staged --redact` passed with no leaks found.

Checked 2026-12-09 on origin/main for Git history view (before Round 2).

- `PYTHONPATH=.:src pytest -q` passed (59 tests). `ruff check .` and `ruff format --check .` passed.
- Followed `examples/history_view/README.md`: `setup_git.sh` created the three-commit Chinese fixture, the scan indexed 2 modules and 3 symbols, and file (`src/catalog.py`) and function (`price_for`) history queries each returned all three commits.
- Read both generated offline HTML reports and verified the three commit subjects, `src/catalog.py` source location, `price_for` symbol, and expandable diff sections. Removed the generated fixture repository after checking it.
- `PYTHONPATH=.:src python3 scripts/smoke_env_guide.py` passed its environment-value isolation check. `gitleaks detect --source . --redact` scanned 2 commits and found no leaks.

Checked 2026-12-09 for Git change-impact analysis.

- Reproduce the end-to-end Git scenario with `uv run --frozen pytest -q tests/test_change_impact.py`. It creates a temporary real Git repository, commits `pricing.calculate_discount` and its `checkout.build_invoice` caller, changes the discount from 10% to 20%, then invokes `python -m atlas change-impact --repo <repo> --base <base> --head <head> --html <report>`. The test asserts the changed function at `src/pricing.py:1`, direct caller at `src/checkout.py:4`, `pricing` and `checkout` module summaries, and the HTML caller-source anchor and source positions. Result: 3 passed.
- The documented console entry was also exercised with `uv run --frozen atlas change-impact --repo <temporary-repository> --base <base> --head <head> --html <report>`. Terminal and HTML output confirmed the same function, caller, module summaries, and source anchor. `uv run --frozen atlas change-impact --help` exited successfully and showed the same `--repo`, `--base`/`--working-tree`, `--head`, repeatable `--file`, and `--html` options used in the [README usage](README.md#查看-git-改动影响); `pyproject.toml` maps the `atlas` command to `codebase_atlas.cli:main`.
- `uv run --frozen pytest -q` passed (53 tests). `uv run --frozen ruff check .`, `uv run --frozen ruff format --check .`, and `uv build` passed.
- `uv run --frozen python scripts/smoke_env_guide.py` passed its environment-value isolation check. Gitleaks scan of the staged changes found no leaks.

Checked 2026-12-09 for the dead-code candidates review.

- `ruff check .` passed and `ruff format --check .` confirmed all 176 Python files are formatted.
- The editable CLI installation in `/tmp/atlas-dc-round2-venv` passed `examples/dead_code_candidates/smoke.py`. The CSV/HTML checks excluded `normalize_name` and `startup_label`, listed `legacy_cache_key` and the `plugin_hook` public entry with the `__all__ 公开导出` flag, and verified both source paths, definition lines, and HTML source anchors.
- `python3 scripts/smoke_env_guide.py` passed its environment-value isolation check. Gitleaks scan of the staged changes found no leaks.

Checked 2026-12-08 for the callers feature.

- `uv run pytest -q` passed (44 tests); Ruff lint and format checks passed, and `uv build` produced the source archive and wheel. `uv run python examples/callers/smoke.py` passed against the installed `.venv/bin/atlas` CLI; the runnable sample app printed `900`.
- `python3 scripts/smoke_env_guide.py` passed its environment-value isolation check. Gitleaks scans of the callers example and staged diff found no leaks.

Checked 2026-12-03.

- `uv build` produced the source archive and wheel; `uv run pytest -q` passed (2 tests).
- Installed-wheel self-scan of this repository indexed 11 modules and 45 symbols.
- Chromium smoke check of the installed package's served index passed: searching for `scan` opened its source excerpt; impact showed importer `src.codebase_atlas.cli` and caller `main`; the module map rendered 8 resolved and 20 unresolved import edges and navigated from `src.codebase_atlas.indexer` to `scan`. No browser page errors occurred.
- A credential-pattern scan of tracked files and the generated self-index found no private keys, common provider tokens, credential assignments, or credential-bearing URLs. No dedicated desensitization scan is configured for this repository.
