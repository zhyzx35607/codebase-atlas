# 本地 Git 改动影响：Round 3 验收记录

验证日期：2026-12-18（UTC）。代码基线：`a459bd9`，叠加本轮两处 Ruff 格式修复；不改变功能逻辑，不修改或跳过 CI、测试及其断言。

## 结果与范围

- `.github/workflows/ci.yml` 的 28 条 `run` 原命令在文档写入前后均完整执行且全部退出 0：253 项测试、23 项 CLI 冒烟、Ruff 检查、格式检查和构建均通过；文档写入前的完整记录输出 `338 files already formatted`，写入后复跑输出 `339 files already formatted`。
- 在独立的真实临时 Git 仓库中，以正式 `uv run atlas scan` 建立索引，再调用 `uv run atlas working-tree-impact`，未以内部函数或模拟 Git 结果代替命令行验收。
- `staged` 使用 HEAD 索引，只映射暂存的折扣修改、删除的旧函数及两个未映射文件；`unstaged` 使用 `git checkout-index` 导出的暂存区快照索引，只映射尚未暂存的税率修改，不混入已暂存改动。
- 两个范围均显示定义源码、直接调用表达式、调用源码行、路径及行号，并通过 `--output` 在被分析仓库外生成完整 Markdown 检查清单。
- 干净仓库的两个范围均输出“没有发现差异文件。”；删除文件保留旧定义片段并标记“已删除”；无法解析的 Python 文件与不支持的 `.txt` 文件分别显示具体未映射原因。
- 分析范围仅为现有索引中可静态解析的 Python 定义及直接调用，不代表完整运行时调用链；Git diff 不包含未跟踪文件。样例中的未跟踪文件保留在工作树中，但未进入报告。

## 只读性证明

扫描与查询前后，`snapshot` 同时记录 `git status --porcelain`（含未跟踪文件）、`git ls-files --stage`、`.git/index` 原始字节 SHA256、暂存与未暂存 binary diff 的 SHA256，以及所有非 `.git` 工作树文件的内容 SHA256。两次 `diff -u`（干净状态、混合改动状态）均无输出并退出 0。索引、报告和快照均写到被分析仓库之外。

混合改动状态始终为 `M  docs/notes.txt`、`M  src/broken.py`、`MM src/pricing.py`、`D  src/retired.py`、`?? src/untracked.py`；Git index SHA256 前后均为 `2f7f01f9995e4cc79d7ae1f8007b1261e8b06d8ed29cdf2e23142833229e7c9a`。下面保留完整前后快照，证明命令没有修改用户内容、暂存区或差异。

## 可重放的完整临时仓库脚本

在项目根目录使用 Bash 执行。Python 为 `3.12.16`，uv 为 `0.13.10`。当前环境无法连接 PyPI，因此使用完整的已有依赖缓存（`UV_CACHE_DIR=/root/.cache/uv UV_OFFLINE=1`）；仍执行原样的 `uv sync --dev`，不跳过同步、检查或构建隔离。脚本仅创建并清理自己的临时目录；Git 身份为虚构示例。

````bash
#!/usr/bin/env bash
set -euo pipefail
export UV_CACHE_DIR=/root/.cache/uv UV_OFFLINE=1

ROOT=$(mktemp -d /tmp/atlas-working-tree-review.XXXXXX)
REPO="$ROOT/shop"
mkdir -p "$REPO/src" "$REPO/docs"
trap 'rm -rf "$ROOT"' EXIT

run() {
  printf '\n$'
  printf ' %q' "$@"
  printf '\n'
  local result=0
  "$@" || result=$?
  printf '[exit %d]\n' "$result"
  return "$result"
}

snapshot() {
  (
    cd "$REPO"
    git --no-optional-locks status --porcelain=v1 --untracked-files=all
    git ls-files --stage
    sha256sum .git/index
    git diff --binary -- | sha256sum
    git diff --cached --binary HEAD -- | sha256sum
    find . -path ./.git -prune -o -type f -print0 |
      sort -z | xargs -0 sha256sum
  ) > "$1"
}

cat > "$REPO/src/pricing.py" <<'PY'
def calculate_discount(amount):
    return amount * 0.1

def calculate_tax(amount):
    return amount * 0.05
PY
cat > "$REPO/src/checkout.py" <<'PY'
from pricing import calculate_discount, calculate_tax

def build_invoice(amount):
    return amount - calculate_discount(amount)

def estimate_tax(amount):
    return calculate_tax(amount)
PY
printf "def deprecated_rule():\n    return 'legacy'\n" > "$REPO/src/retired.py"
printf 'def broken(:\n    pass\n' > "$REPO/src/broken.py"
printf 'Baseline documentation.\n' > "$REPO/docs/notes.txt"

run git -C "$REPO" init --quiet --template=
run git -C "$REPO" config user.name 'Atlas Review'
run git -C "$REPO" config user.email atlas-review@example.invalid
run git -C "$REPO" add --all
run git -C "$REPO" commit --quiet -m '建立临时验收基线'

run snapshot "$ROOT/clean.before"
run uv run atlas scan "$REPO" --out "$ROOT/atlas-head"
run uv run atlas working-tree-impact --repo "$REPO" --scope staged --atlas "$ROOT/atlas-head"
run uv run atlas working-tree-impact --repo "$REPO" --scope unstaged --atlas "$ROOT/atlas-head"
run snapshot "$ROOT/clean.after"
run diff -u "$ROOT/clean.before" "$ROOT/clean.after"

run sed -i 's/amount \* 0.1/amount * 0.2/' "$REPO/src/pricing.py"
printf 'def broken(:\n    return 1\n' > "$REPO/src/broken.py"
printf 'Updated documentation.\n' > "$REPO/docs/notes.txt"
run git -C "$REPO" add -- src/pricing.py src/broken.py docs/notes.txt
run git -C "$REPO" rm -- src/retired.py
run mkdir "$ROOT/staged-baseline"
run git -C "$REPO" checkout-index --all "--prefix=$ROOT/staged-baseline/"
run sed -i 's/amount \* 0.05/amount * 0.07/' "$REPO/src/pricing.py"
printf 'def untracked_rule():\n    return True\n' > "$REPO/src/untracked.py"

run snapshot "$ROOT/changed.before"
run cat "$ROOT/changed.before"
run uv run atlas scan "$ROOT/staged-baseline" --out "$ROOT/atlas-staged"
run uv run atlas working-tree-impact --repo "$REPO" --scope staged --atlas "$ROOT/atlas-head" --output "$ROOT/staged.md"
run uv run atlas working-tree-impact --repo "$REPO" --scope unstaged --atlas "$ROOT/atlas-staged" --output "$ROOT/unstaged.md"
run cat "$ROOT/staged.md"
run cat "$ROOT/unstaged.md"
run snapshot "$ROOT/changed.after"
run cat "$ROOT/changed.after"
run diff -u "$ROOT/changed.before" "$ROOT/changed.after"
printf '\n验收通过：干净与混合改动状态、Git index 字节、暂存/未暂存差异及所有工作树文件内容均保持不变。\n'
````

## 正式命令行的完整输出

执行上述脚本，整体退出码为 **0**。以下仅将随机临时根目录 `/tmp/atlas-working-tree-review.klSYXz` 统一替换为 `[TEMP]`，保留全部命令、输出、逐条退出码及 Markdown 正文；未删节结果。

````text

$ git -C [TEMP]/shop init --quiet --template=
[exit 0]

$ git -C [TEMP]/shop config user.name Atlas\ Review
[exit 0]

$ git -C [TEMP]/shop config user.email atlas-review@example.invalid
[exit 0]

$ git -C [TEMP]/shop add --all
[exit 0]

$ git -C [TEMP]/shop commit --quiet -m 建立临时验收基线
[exit 0]

$ snapshot [TEMP]/clean.before
[exit 0]

$ uv run atlas scan [TEMP]/shop --out [TEMP]/atlas-head
已索引 4 个模块和 5 个符号，索引位置：[TEMP]/atlas-head
[exit 0]

$ uv run atlas working-tree-impact --repo [TEMP]/shop --scope staged --atlas [TEMP]/atlas-head
没有发现差异文件。
[exit 0]

$ uv run atlas working-tree-impact --repo [TEMP]/shop --scope unstaged --atlas [TEMP]/atlas-head
没有发现差异文件。
[exit 0]

$ snapshot [TEMP]/clean.after
[exit 0]

$ diff -u [TEMP]/clean.before [TEMP]/clean.after
[exit 0]

$ sed -i s/amount\ \\\*\ 0.1/amount\ \*\ 0.2/ [TEMP]/shop/src/pricing.py
[exit 0]

$ git -C [TEMP]/shop add -- src/pricing.py src/broken.py docs/notes.txt
[exit 0]

$ git -C [TEMP]/shop rm -- src/retired.py
rm 'src/retired.py'
[exit 0]

$ mkdir [TEMP]/staged-baseline
[exit 0]

$ git -C [TEMP]/shop checkout-index --all --prefix=[TEMP]/staged-baseline/
[exit 0]

$ sed -i s/amount\ \\\*\ 0.05/amount\ \*\ 0.07/ [TEMP]/shop/src/pricing.py
[exit 0]

$ snapshot [TEMP]/changed.before
[exit 0]

$ cat [TEMP]/changed.before
M  docs/notes.txt
M  src/broken.py
MM src/pricing.py
D  src/retired.py
?? src/untracked.py
100644 e31bccad7f4f4e1e32e7172fe44db9602aa37b9a 0	docs/notes.txt
100644 5bcfb06a3d71d742d06f536436f44aa54c0ca896 0	src/broken.py
100644 c3c913a5440a5ffa15b018c360d89ef4ce5f7af4 0	src/checkout.py
100644 d67254d7d5fac80093cb1f8cf479b2607ffb97df 0	src/pricing.py
2f7f01f9995e4cc79d7ae1f8007b1261e8b06d8ed29cdf2e23142833229e7c9a  .git/index
2e9682b50355f33071d79460c4f496ae68f9b472b2b138cc50c0173f60466ad2  -
1fe63e4396455297240da08c5a2555247ce75ac5afe99f9d9f651fb2451210c4  -
dab73b458f40c9a7440646af793cf50a7ca9014ebd52f11449dfa6327e87db69  ./docs/notes.txt
e6938fd8f563665fcaefec05805213a62ed5a1fa7a136aa6aad7c16602ca1da8  ./src/broken.py
59464b0be3d0a3741d614f324156ce945449754b908c8daa6f3a8645eb4a7955  ./src/checkout.py
57fb33d21fd619b35593dea2bd3892bb26f01aa0d2a8e8c0c31ecba16a90a8f3  ./src/pricing.py
1ce9cf263dcd5abe0ad5d8c1a97ca9c6b905dc7aca0b51bd7f78a47c8ab691a2  ./src/untracked.py
[exit 0]

$ uv run atlas scan [TEMP]/staged-baseline --out [TEMP]/atlas-staged
已索引 3 个模块和 4 个符号，索引位置：[TEMP]/atlas-staged
[exit 0]

$ uv run atlas working-tree-impact --repo [TEMP]/shop --scope staged --atlas [TEMP]/atlas-head --output [TEMP]/staged.md
工作区改动影响：暂存区（HEAD → Git index）
差异文件（4）
- docs/notes.txt（M；新增 1 行，删除 1 行）
  未映射：仅支持 Python 文件的符号和调用关系分析。
- src/broken.py（M；新增 1 行，删除 1 行）
  未映射：索引中的 Python 文件解析失败：SyntaxError at line 1: invalid syntax
- src/pricing.py（M；新增 1 行，删除 1 行）
  定义：pricing.calculate_discount（src/pricing.py:1；已修改）
    def calculate_discount(amount):
        return amount * 0.2
  直接调用方（静态，1）
    checkout.build_invoice（src/checkout.py:4）
      调用：calculate_discount(amount)
      源码：return amount - calculate_discount(amount)
- src/retired.py（D；新增 0 行，删除 2 行）
  定义：retired.deprecated_rule（src/retired.py:1；已删除）
    def deprecated_rule():
        return 'legacy'
  直接调用方（静态，0）
    未发现索引中可静态解析的直接调用方。
限制：静态分析仅依据现有索引中可解析的定义和直接调用，可能遗漏反射、动态导入、运行时派发及其他动态关系；结果不等同于完整的运行时调用链。; Git diff 不包含未跟踪文件；请先将新文件加入 Git 索引后再分析。
已生成工作区改动影响检查清单：[TEMP]/staged.md
[exit 0]

$ uv run atlas working-tree-impact --repo [TEMP]/shop --scope unstaged --atlas [TEMP]/atlas-staged --output [TEMP]/unstaged.md
工作区改动影响：未暂存工作区（Git index → 工作区）
差异文件（1）
- src/pricing.py（M；新增 1 行，删除 1 行）
  定义：pricing.calculate_tax（src/pricing.py:4；已修改）
    def calculate_tax(amount):
        return amount * 0.07
  直接调用方（静态，1）
    checkout.estimate_tax（src/checkout.py:7）
      调用：calculate_tax(amount)
      源码：return calculate_tax(amount)
限制：静态分析仅依据现有索引中可解析的定义和直接调用，可能遗漏反射、动态导入、运行时派发及其他动态关系；结果不等同于完整的运行时调用链。; Git diff 不包含未跟踪文件；请先将新文件加入 Git 索引后再分析。
已生成工作区改动影响检查清单：[TEMP]/unstaged.md
[exit 0]

$ cat [TEMP]/staged.md
# 工作区改动影响检查清单

范围：暂存区（HEAD → Git index）

## [ ] `docs/notes.txt`（M；新增 1 行，删除 1 行）

- 未映射：仅支持 Python 文件的符号和调用关系分析。

## [ ] `src/broken.py`（M；新增 1 行，删除 1 行）

- 未映射：索引中的 Python 文件解析失败：SyntaxError at line 1: invalid syntax

## [ ] `src/pricing.py`（M；新增 1 行，删除 1 行）

- 定义：`pricing.calculate_discount`（`src/pricing.py:1`；已修改）

```python
def calculate_discount(amount):
    return amount * 0.2
```

- 直接调用方（静态，1）
  - `checkout.build_invoice`（`src/checkout.py:4`）
    - 调用：`calculate_discount(amount)`
    - 源码：`return amount - calculate_discount(amount)`

## [ ] `src/retired.py`（D；新增 0 行，删除 2 行）

- 定义：`retired.deprecated_rule`（`src/retired.py:1`；已删除）

```python
def deprecated_rule():
    return 'legacy'
```

- 直接调用方（静态，0）
  - 未发现索引中可静态解析的直接调用方。

## 限制

- 静态分析仅依据现有索引中可解析的定义和直接调用，可能遗漏反射、动态导入、运行时派发及其他动态关系；结果不等同于完整的运行时调用链。
- Git diff 不包含未跟踪文件；请先将新文件加入 Git 索引后再分析。
[exit 0]

$ cat [TEMP]/unstaged.md
# 工作区改动影响检查清单

范围：未暂存工作区（Git index → 工作区）

## [ ] `src/pricing.py`（M；新增 1 行，删除 1 行）

- 定义：`pricing.calculate_tax`（`src/pricing.py:4`；已修改）

```python
def calculate_tax(amount):
    return amount * 0.07
```

- 直接调用方（静态，1）
  - `checkout.estimate_tax`（`src/checkout.py:7`）
    - 调用：`calculate_tax(amount)`
    - 源码：`return calculate_tax(amount)`

## 限制

- 静态分析仅依据现有索引中可解析的定义和直接调用，可能遗漏反射、动态导入、运行时派发及其他动态关系；结果不等同于完整的运行时调用链。
- Git diff 不包含未跟踪文件；请先将新文件加入 Git 索引后再分析。
[exit 0]

$ snapshot [TEMP]/changed.after
[exit 0]

$ cat [TEMP]/changed.after
M  docs/notes.txt
M  src/broken.py
MM src/pricing.py
D  src/retired.py
?? src/untracked.py
100644 e31bccad7f4f4e1e32e7172fe44db9602aa37b9a 0	docs/notes.txt
100644 5bcfb06a3d71d742d06f536436f44aa54c0ca896 0	src/broken.py
100644 c3c913a5440a5ffa15b018c360d89ef4ce5f7af4 0	src/checkout.py
100644 d67254d7d5fac80093cb1f8cf479b2607ffb97df 0	src/pricing.py
2f7f01f9995e4cc79d7ae1f8007b1261e8b06d8ed29cdf2e23142833229e7c9a  .git/index
2e9682b50355f33071d79460c4f496ae68f9b472b2b138cc50c0173f60466ad2  -
1fe63e4396455297240da08c5a2555247ce75ac5afe99f9d9f651fb2451210c4  -
dab73b458f40c9a7440646af793cf50a7ca9014ebd52f11449dfa6327e87db69  ./docs/notes.txt
e6938fd8f563665fcaefec05805213a62ed5a1fa7a136aa6aad7c16602ca1da8  ./src/broken.py
59464b0be3d0a3741d614f324156ce945449754b908c8daa6f3a8645eb4a7955  ./src/checkout.py
57fb33d21fd619b35593dea2bd3892bb26f01aa0d2a8e8c0c31ecba16a90a8f3  ./src/pricing.py
1ce9cf263dcd5abe0ad5d8c1a97ca9c6b905dc7aca0b51bd7f78a47c8ab691a2  ./src/untracked.py
[exit 0]

$ diff -u [TEMP]/changed.before [TEMP]/changed.after
[exit 0]

验收通过：干净与混合改动状态、Git index 字节、暂存/未暂存差异及所有工作树文件内容均保持不变。
````

## 完整 CI 原命令与输出

执行时间：完整记录为 `2026-12-18T02:15:03Z` 至 `2026-12-18T02:17:46Z`。在仓库根目录，将 `sed -n 's/^      - run: //p' .github/workflows/*.yml` 提取的每条原命令依序交给 `bash -c "$command"` 执行，记录结果并在非零退出码处停止；28 条均退出 0。文档写入后于 `2026-12-18T02:21:58Z` 至 `2026-12-18T02:24:44Z` 用同一方式复跑，28 条仍全部退出 0，`uv run pytest` 为 253 passed，格式检查输出 `339 files already formatted`。下方输出中的额外 Git/CLI 命令是冒烟脚本打印的子命令，而非替换工作流步骤。

仅将工作区绝对路径统一为 `[WORKSPACE]`，将运行环境的临时目录根统一为 `[TEMP]`；其余输出完整保留。

````text
UTC start: 2026-12-18T02:15:03Z
UV_CACHE_DIR=/root/.cache/uv
UV_OFFLINE=1
uv 0.13.10 (x86_64-unknown-linux-gnu)
Python 3.12.16

$ uv sync --dev
Resolved 11 packages in 1ms
Checked 7 packages in 0.31ms
[exit 0]

$ uv run pytest
============================= test session starts ==============================
platform linux -- Python 3.12.16, pytest-9.2.0, pluggy-1.7.0
rootdir: [WORKSPACE]
configfile: pyproject.toml
testpaths: tests, atlas/endpoint_explorer/tests
collected 253 items

tests/test_api_catalog.py ......                                         [  2%]
tests/test_api_diff_cli.py ...                                           [  3%]
tests/test_api_route_map_cli.py ...                                      [  4%]
tests/test_architecture.py ......                                        [  7%]
tests/test_architecture_cli.py .....                                     [  9%]
tests/test_architecture_diagram_cli.py ...                               [ 10%]
tests/test_architecture_report_cli.py .                                  [ 10%]
tests/test_callers.py .....                                              [ 12%]
tests/test_change_hotspots_smoke.py .                                    [ 13%]
tests/test_change_impact.py ...                                          [ 14%]
tests/test_change_impact_query_cli.py ...                                [ 15%]
tests/test_change_review_map.py ........                                 [ 18%]
tests/test_changed_files_test_map.py ...                                 [ 19%]
tests/test_config_usage.py ..                                            [ 20%]
tests/test_config_usage_cli.py ...                                       [ 21%]
tests/test_database_map.py ..                                            [ 22%]
tests/test_dead_code_candidates.py .                                     [ 22%]
tests/test_dependency_map_cli.py ........                                [ 26%]
tests/test_duplicate_blocks_cli.py .                                     [ 26%]
tests/test_env_map_cli.py .                                              [ 26%]
tests/test_file_churn_report.py ..                                       [ 27%]
tests/test_file_history_cli.py ...                                       [ 28%]
tests/test_git_ownership.py ..                                           [ 29%]
tests/test_history.py .....                                              [ 31%]
tests/test_history_view.py ....                                          [ 33%]
tests/test_impact_explorer.py ....                                       [ 34%]
tests/test_impact_report_smoke.py .                                      [ 35%]
tests/test_incremental_index_cli_output.py ....                          [ 36%]
tests/test_incremental_index_refresh.py .....                            [ 38%]
tests/test_incremental_reference_reconciliation.py ...                   [ 39%]
tests/test_indexer.py ..                                                 [ 40%]
tests/test_module_deps_cli.py ...                                        [ 41%]
tests/test_module_graph_smoke.py ..                                      [ 42%]
tests/test_module_impact_cli.py ...........                              [ 47%]
tests/test_module_overview_cli.py ...                                    [ 48%]
tests/test_module_reference_cli.py .                                     [ 48%]
tests/test_module_risk_heatmap.py ...                                    [ 49%]
tests/test_module_risk_heatmap_cli.py ..                                 [ 50%]
tests/test_reading_tours.py ..                                           [ 51%]
tests/test_repository_tour_cli.py ..                                     [ 52%]
tests/test_review.py ..                                                  [ 52%]
tests/test_route_map.py ...                                              [ 54%]
tests/test_route_map_extract.py ..                                       [ 54%]
tests/test_routes.py ....                                                [ 56%]
tests/test_symbol_calls.py .........                                     [ 60%]
tests/test_symbol_impact_report_cli.py ..                                [ 60%]
tests/test_symbol_lookup_script.py ..                                    [ 61%]
tests/test_symbol_query_cli.py ..............                            [ 67%]
tests/test_symbol_search_api.py ...........                              [ 71%]
tests/test_symbol_search_cli_output.py ...............                   [ 77%]
tests/test_symbol_search_options.py .................................... [ 91%]
..                                                                       [ 92%]
tests/test_symbol_search_render.py ...........                           [ 96%]
tests/test_symbol_search_script.py ..                                    [ 97%]
tests/test_symbol_search_smoke.py .                                      [ 98%]
tests/test_symbol_usage_cli.py ..                                        [ 98%]
tests/test_todo_browser_cli.py .                                         [ 99%]
tests/test_todo_map_cli.py .                                             [ 99%]
atlas/endpoint_explorer/tests/test_endpoint_cli.py .                     [100%]

======================= 253 passed in 107.46s (0:01:47) ========================
[exit 0]

$ uv run python scripts/smoke_module_overview.py
模块概览冒烟通过：Git 样例、全局/包语言统计、Markdown、只读索引与缺失索引提示。
[exit 0]

$ uv run python scripts/smoke_repository_tour.py
仓库导览冒烟通过：Git 样例、模块依赖、入口、Markdown、JSON 和空仓中文提示。
[exit 0]

$ uv run python scripts/smoke_file_churn_report.py
文件变更频率冒烟验证通过：已检查真实提交频次、范围筛选、排名、数量限制、日期查询和 Markdown 导出。
[exit 0]

$ uv run python scripts/smoke_directory_contributors.py
目录贡献者冒烟验证通过：真实 Git 提交、日期与目录筛选、贡献者排行及无提交提示均符合预期。
[exit 0]

$ uv run python scripts/smoke_large_file_report.py
大文件报告冒烟验证通过：真实 Git 仓库、两种排序、数量限制、指标及源码链接均已核对。
[exit 0]

$ uv run python scripts/smoke_module_risk_heatmap.py
模块风险热力图冒烟通过：风险排序、日期过滤和 Markdown 导出均已核对。
[exit 0]

$ uv run python scripts/smoke_dependency_graph.py
依赖图网页冒烟通过：真实 Git 仓库、CLI 导出、模块和有向依赖边均已核对。
[exit 0]

$ uv run python scripts/smoke_module_dependency_map.py
$ git init --quiet --template=
$ git add -- app
$ git -c 'user.name=Atlas Smoke' -c user.email=atlas-smoke@example.invalid commit --quiet -m '添加模块依赖图冒烟样例'
$ [WORKSPACE]/.venv/bin/python -m atlas dependency-map [TEMP]/atlas-module-dependency-map-wmqrtolc/project --format mermaid
[通过] Mermaid 含 6 个模块和 3 条直接依赖边，方向、去重和数量均正确。
$ [WORKSPACE]/.venv/bin/python -m atlas dependency-map [TEMP]/atlas-module-dependency-map-wmqrtolc/project --format mermaid --out [TEMP]/atlas-module-dependency-map-wmqrtolc/reports/dependency-map.mmd
[通过] Mermaid 导出文件与标准输出一致。
$ [WORKSPACE]/.venv/bin/python -m atlas dependency-map [TEMP]/atlas-module-dependency-map-wmqrtolc/empty-project --format mermaid
[通过] 无直接依赖的模块及无可分析模块的项目均有中文提示。
$ [WORKSPACE]/.venv/bin/python -m atlas module-deps [TEMP]/atlas-module-dependency-map-wmqrtolc/project app.strat
[通过] 查询不存在的模块返回错误并提示候选模块 app.start。
$ [WORKSPACE]/.venv/bin/python -m atlas dependency-map [TEMP]/atlas-module-dependency-map-wmqrtolc/project
[通过] 默认 HTML 包含模块、依赖边和源码链接。
模块依赖图冒烟通过。
[exit 0]

$ uv run python scripts/smoke_api_change_report.py
公开接口差异冒烟通过：新增、删除、签名变化、源码位置及 Markdown 文件均已核对。
[exit 0]

$ uv run python scripts/smoke_current_pytest_recovery.py
$ git init -q [TEMP]/atlas-current-pytest-jiyb6pbq
退出码：0
stdout:
(empty)
stderr:
(empty)
示例源码：src/recovery.py
1: def recover_current_pytest_root_cause():
2:     return "verified"
$ [WORKSPACE]/.venv/bin/atlas scan [TEMP]/atlas-current-pytest-jiyb6pbq --out [TEMP]/atlas-current-pytest-jiyb6pbq/.atlas
退出码：0
stdout:
已索引 1 个模块和 1 个符号，索引位置：[TEMP]/atlas-current-pytest-jiyb6pbq/.atlas
stderr:
(empty)
索引符号：{"end_lineno": 2, "id": "recovery:recover_current_pytest_root_cause@1", "kind": "function", "lineno": 1, "module": "recovery", "name": "recover_current_pytest_root_cause", "path": "src/recovery.py", "qualname": "recover_current_pytest_root_cause", "source": "def recover_current_pytest_root_cause():\n    return \"verified\"\n", "start_lineno": 1}
$ [WORKSPACE]/.venv/bin/atlas search recover_current_pytest --atlas [TEMP]/atlas-current-pytest-jiyb6pbq/.atlas --kind function
退出码：0
stdout:
函数  recover_current_pytest_root_cause  src/recovery.py:1
  1 | def recover_current_pytest_root_cause():
  2 |     return "verified"
stderr:
(empty)
CLI 冒烟检查通过：recover_current_pytest_root_cause 准确定位到 src/recovery.py:1。
[exit 0]

$ uv run python scripts/smoke_symbol_search.py
[通过] 临时 Git 仓库已初始化并提交样例，scan 已生成 .atlas/index.json
[通过] 类型筛选与定义定位：函数 build_catalog catalog.py:5
[通过] 类型筛选与定义定位：类 Catalog catalog.py:1
[通过] 调用位置：build_catalog(items) checkout.py:4
[通过] 同名函数定位：catalog_primary.py:1、catalog_archive.py:1
[通过] 无匹配查询返回明确提示
[通过] 正文搜索、Python/Rust 语言筛选及 py/rs 别名，路径和行号准确
[通过] --path、--context 和 --limit：text_samples/notes.py:3，上下文第 2–4 行
[通过] HTML 阅读页：text_samples/notes.py:3、:8，源码行锚点与本机链接可跳转
符号搜索冒烟通过：临时 Git 提交、真实 CLI、类型筛选、定义位置、重复名称、调用位置、无匹配提示、正文与语言筛选、上下文与数量限制、HTML 源码锚点。
[exit 0]

$ uv run python scripts/smoke_symbol_lookup.py
[通过] 已在临时 Git 仓库运行真实 CLI scan，生成 atlas/index.json
[通过] 精确查询命中两个同名定义，行号及多个静态调用位置均准确
[通过] 无匹配查询显示简体中文提示
符号查询冒烟通过：临时 Git 仓库中的真实 CLI 命中、调用和无匹配验证。
[exit 0]

$ uv run python scripts/smoke_symbol_context_pack.py
符号上下文包 CLI 烟测通过：定义、真实引用、消歧、参数校验与源码只读均已验证。
[exit 0]

$ uv run python scripts/smoke_symbol_impact_report.py
符号影响报告冒烟通过：已核对 Python/Rust 调用、新增与重命名符号、无引用及无匹配/歧义提示、中文路径、终端/Markdown 输出及源码树只读性。
[exit 0]

$ uv run python scripts/smoke_symbol_usage.py
符号使用冒烟通过：真实索引、查询行号、Markdown 导出和无匹配提示均已核对。
[exit 0]

$ uv run python scripts/smoke_changed_symbol_impact.py
改动符号影响冒烟通过：函数、类型构造、调用源码行号、文件筛选、Markdown 导出、无调用与未索引提示及只读性均已核对。
[exit 0]

$ uv run python scripts/smoke_incremental_index.py
增量索引冒烟通过：真实 Git 工作区已更新，并定位到 app.py:1 的 helper 符号。
[exit 0]

$ uv run python scripts/smoke_incremental_index_refresh.py
增量索引刷新冒烟通过：真实 CLI 已验证首次查询、修改后刷新与再次查询、新增、删除、路径范围、JSON 查询和重复刷新。
[exit 0]

$ uv run python scripts/smoke_change_review_map.py
变更审查地图冒烟通过：真实 Git 差异、源码位置、Markdown 导出与只读性均已核对。
[exit 0]

$ uv run python scripts/smoke_changed_files_test_map.py
变更文件测试地图冒烟验证通过：工作区、提交范围映射和 Markdown 导出均正常。
[exit 0]

$ uv run python scripts/smoke_change_impact.py
Git 改动影响冒烟通过：已核对变更符号、定义、调用位置及两类中文提示。
[exit 0]

$ uv run python scripts/smoke_change_impact_report.py
变更模块影响冒烟通过：真实 Git 差异、Atlas 索引、下游依赖链、Markdown、缺失索引及未匹配/无影响提示均已核对。
[exit 0]

$ uv run python scripts/smoke_working_tree_impact.py
暂存与未暂存改动影响冒烟通过：已核对定义与源码片段、直接调用路径/行号/片段、已删除符号、非 Python 文件未映射、范围隔离、外部 Markdown 导出、无差异提示及 Git 状态/index 保持。
[exit 0]

$ uv run ruff check .
All checks passed!
[exit 0]

$ uv run ruff format --check .
338 files already formatted
[exit 0]

$ uv build
Building source distribution...
Building wheel from source distribution...
Successfully built dist/codebase_atlas-1.0.0.tar.gz
Successfully built dist/codebase_atlas-1.0.0-py3-none-any.whl
[exit 0]

UTC end: 2026-12-18T02:17:46Z
````

## 脱敏与 secret 检查

环境值隔离冒烟、敏感默认值脱敏测试、Git 历史 secret 扫描及差异空白检查均退出 0。以下仅移除终端 ANSI 颜色控制符，完整保留命令与结果。

````text
$ uv run python scripts/smoke_env_guide.py
env-guide CLI 冒烟检查通过：变量、默认值、动态名称、源码链接和环境值隔离均正常。
[exit 0]

$ uv run pytest -q tests/test_api_catalog.py::test_sensitive_defaults_are_redacted_from_catalog_outputs
.                                                                        [100%]
1 passed in 0.49s
[exit 0]

$ gitleaks detect --source . --redact --no-banner
2:17AM INF 22 commits scanned.
2:17AM INF scan completed in 2.57s
2:17AM INF no leaks found
[exit 0]

$ git diff --check
[exit 0]
````
