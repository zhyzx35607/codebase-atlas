# Validation record

<a id="config-usage"></a>

## 2026-12-12 环境变量读取位置与默认值

在仓库根目录运行安装后的 CLI。以下是终端实际输出，未合并同名变量的不同读取点。

```text
$ uv run codebase-atlas config-usage examples/config_usage
环境变量源码清单：config_usage
仅扫描 Python 源码，不读取 `.env` 或进程环境值。敏感默认值内容会隐藏。

APP_PORT
  app.py:8  [os.getenv]  默认值：字面量：'8000'
  settings.py:8  [os.environ.get]  默认值：字面量：'8080'
  settings.py:13  [os.environ[]]  默认值：未提供默认表达式

APP_TIMEOUT
  settings.py:23  [os.getenv]  默认值：默认表达式无法静态确认

待人工确认的动态变量名（2 处）
  app.py:13  [os.getenv] name  默认值：未提供默认表达式
  settings.py:18  [os.environ.get] f'APP_{suffix}'  默认值：字面量：'动态默认值'

$ uv run codebase-atlas config-usage examples/config_usage --name APP_PORT
环境变量源码清单：config_usage
仅扫描 Python 源码，不读取 `.env` 或进程环境值。敏感默认值内容会隐藏。

APP_PORT
  app.py:8  [os.getenv]  默认值：字面量：'8000'
  settings.py:8  [os.environ.get]  默认值：字面量：'8080'
  settings.py:13  [os.environ[]]  默认值：未提供默认表达式

$ uv run codebase-atlas config-usage examples/config_usage --name APP_TIMEOUT
环境变量源码清单：config_usage
仅扫描 Python 源码，不读取 `.env` 或进程环境值。敏感默认值内容会隐藏。

APP_TIMEOUT
  settings.py:23  [os.getenv]  默认值：默认表达式无法静态确认

$ uv run codebase-atlas config-usage examples/config_usage --name APP_UNKNOWN
未找到环境变量“APP_UNKNOWN”的确定读取位置。
```

全量命令加 `--output .tmp/config-validation/report.txt` 后，用 `cmp` 对比保存的文件和不带 `--output` 的标准输出，逐字节相同。按名结果不含动态名称，也不会把动态名称猜成 `APP_UNKNOWN`。

### 不执行目标源码，不打开 `.env`

在 Linux 上执行 `uv sync --locked --dev` 后，用临时 Git 仓库验证。将可解析的诱饵写入受 Git 跟踪的 `.env`，只更改时间戳，并创建指向它的 `alias.py`。目标源码一旦执行就会创建标记并报错。直接跟踪已安装的 CLI 和子进程，避免把安装工具的文件操作算入扫描。

```sh
set -eu
work=$(mktemp -d)
project=$work/probe
mkdir "$project"
git -C "$project" init -q
printf 'import os\nDECOY = os.getenv("ENV_DECOY")\n' > "$project/.env"
git -C "$project" add -f .env
git -C "$project" -c user.name=Fixture -c user.email=fixture@example.invalid commit -qm init
touch -d '2001-01-01' "$project/.env"
ln -s .env "$project/alias.py"
printf 'import os\nfrom pathlib import Path\nPath(__file__).parent.joinpath("marker").touch()\nraise RuntimeError()\nport = os.getenv("APP_PORT", "8000")\n' > "$project/settings.py"
for value in first second; do
  APP_PORT=$value strace -f -e trace=open,openat,openat2 -o "$work/$value.log" \
    .venv/bin/codebase-atlas config-usage "$project" > "$work/$value.txt"
  test ! -e "$project/marker"
  grep -cE '"([^"]*/)?settings\.py"' "$work/$value.log"
  if grep -E '"([^"]*/)?(\.env|alias\.py)"' "$work/$value.log"; then exit 1; fi
  if grep -E 'ENV_DECOY|first|second' "$work/$value.txt"; then exit 1; fi
done
cmp "$work/first.txt" "$work/second.txt"
```

两次均成功，`settings.py` 每次打开 1 次，`.env` 和 `alias.py` 均为 0 次；未创建 `marker`，两份报告完全相同。唯一读取点为 `settings.py:5  [os.getenv]  默认值：字面量：'8000'`。另运行 `uv run python scripts/smoke_env_guide.py` 通过，CLI 回归测试也确认 `APP_TOKEN` 的测试字面量被隐藏。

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
