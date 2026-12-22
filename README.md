# Codebase Atlas：本地代码浏览与变更影响分析工具

## 简介

Codebase Atlas 是一款在本机运行的静态代码浏览与分析工具。它为 Python 项目建立可点击的代码索引，也能扫描 Python 和 Rust 项目的模块依赖。你可以在终端模糊搜索函数、类、方法和文件，直接阅读带行号的源码片段，也可以在浏览器中查看源码与导入关系；给定两个 Git 版本或当前工作区后，还能直接看到变更符号、所属模块和静态可解析的直接调用者。

`traceback` 命令还可将标准 Python 异常堆栈中的调用帧对应到指定目录里的源码，并在终端显示或导出 Markdown 阅读清单。

索引和报告保存在指定的本地目录中。命令只读取本机源码和 Git 数据，不会把项目源码上传到远程服务。

[安装与快速开始](#安装与快速开始) · [根据 Python traceback 定位源码](#根据-python-traceback-定位源码) · [搜索符号定义](#模糊搜索函数类方法和文件) · [搜索源码内容](#全文搜索与路径语言筛选) · [导出搜索 JSON](#导出-json-供脚本使用) · [导出 HTML 报告](#导出-html-离线报告) · [HTML 搜索阅读页](#在-html-阅读页中搜索并跳转源码) · [查看符号调用位置](#搜索符号定义并查看调用位置) · [生成符号上下文包](#生成符号上下文包) · [查询函数调用者](#查找-python-函数的调用者) · [模块概览](#生成模块概览) · [模块依赖图](#生成可分享的模块依赖图) · [仓库导览](#生成仓库导览) · [项目模块导览](#生成项目模块导览) · [大文件热点](#查看大文件与代码行数热点) · [变更审查地图](#变更审查地图) · [比较 Git 提交的模块影响](#比较-git-提交的模块影响) · [比较 Git 基准与当前工作区](#比较-git-基准与当前工作区) · [比较 Git 版本的模块依赖边](#比较-git-版本的模块依赖边) · [Git 改动影响](#查看-git-改动影响) · [分别分析暂存与未暂存改动](#分别分析暂存与未暂存改动) · [变更文件的模块影响](#查询变更文件的模块影响) · [模块依赖路径](#查询模块之间的依赖路径) · [模块循环](#查询模块的实际闭合循环) · [开发](#开发)

## 功能亮点

- 使用 `scan` 为 Python 项目生成浏览器索引，查看符号、源码、路由和架构图。
- 使用 `traceback` 将标准 Python traceback 的调用帧映射到指定目录内的源码，按原顺序保留重复帧，并标出异常对应的源码行；结果可显示在终端或导出为 Markdown。
- 使用 `incremental-index` 在首次扫描后只更新新增或修改的文件，处理删除文件，并在解析失败后保留可用的旧索引以便重试。
- 使用 `api-route-map` 生成可离线搜索的 FastAPI 和 Flask 路由地图，查看 HTTP 方法、处理函数及可点击的源码行号。
- 使用 `search` 模糊查找 Python、Rust 符号定义，或以 `--mode text` 搜索源码内容；支持路径、语言、类型筛选及上下文片段，可导出 JSON 和带行号跳转的离线 HTML 报告。
- 使用 `symbol-usage` 查询已索引函数、类或方法的定义与引用位置，并将带有项目相对路径、行号和引用片段的结果输出为 Markdown。
- 使用 `symbol-context` 将函数或类型的定义、直接引用位置和代码片段整理为可直接用于评审或讨论的 Markdown 上下文包。
- 使用 `architecture-report` 生成项目技术栈、主要入口和关键依赖的可浏览概览，并从报告跳转到源码。
- 使用 `repository-tour` 扫描项目并生成模块清单、静态模块依赖和常见入口点的 Markdown 或 JSON 导览。
- 使用 `module-guide` 按目录整理项目模块，说明模块用途、主要文件和入口位置，并生成 Markdown 或 JSON 导览。
- 使用 `module-overview` 按包汇总已有索引中的文件数和语言分布，并可导出 Markdown。
- 使用 `large-files` 按文件大小或源码行数排序，生成可筛选、可离线浏览并链接回源码的大文件审查清单。
- 使用 `dependency-map` 为 Python 或 Rust 项目生成可编辑、可分享的 Mermaid 模块依赖图，或可离线浏览的 HTML 图表。Mermaid 节点显示直接依赖与被依赖数量，帮助定位依赖集中的模块。`graph` 还可同时导出 JSON 数据。
- 使用 `module-deps` 查询指定模块的依赖关系，或用 `module-impact` 查找依赖该模块的直接模块；结果可在终端查看或导出。
- 使用 `module-route` 查找两个模块之间的静态依赖路径，并以文本或 JSON 格式输出路径结果。
- 使用 `module-cycles` 查找实际闭合且经过指定模块的静态依赖循环，可限制结果数量并导出 Markdown。
- 使用 `change-module-impact` 按指定文件、当前工作区或 Git 基准/目标版本分析变更文件的模块影响，并可导出 Markdown 或 JSON。
- 使用 `revision-dependency-diff` 比较两个 Git 版本的静态模块依赖边，列出新增和移除的边，并可导出 Markdown 报告。
- 使用 `change-impact-query` 根据已索引文件、符号或 Git 工作区中的已跟踪改动查询影响范围；文件查询会汇总该文件的全部已索引符号，并区分直接调用方与传递依赖模块，可将 Markdown 报告导出到文件。
- 使用 `working-tree-impact --scope staged` 从 Git 暂存快照列出改动文件及直接引用它们的模块，提供仓库相对路径和源码行号，无需预建 Atlas 索引。
- 使用 `module-risk-heatmap` 综合模块依赖复杂度与近期提交频率，排序查看值得优先关注的变更风险模块，并可导出 Markdown。
- 使用 `architecture-diagram` 将已索引项目的模块依赖按目录层级汇总为 Mermaid 图，并标明循环依赖，便于继续编辑和分享。
- 使用 `callers` 沿调用链查找 Python 函数的调用位置；使用 `impact` 和 `review` 分析符号影响范围与代码变更风险。
- 使用 `impact --base BASE` 将 Git 基准与当前工作区比较，或使用 `impact --base BASE --head HEAD` 比较两个 Git 提交；两种模式都直接扫描 Python、Rust 源码中的静态模块依赖，不需要已有 Atlas 索引。
- 使用 `change-review-map` 汇总当前工作区相对于 Git 基准版本的文件差异、变更符号、源码证据和直接调用者，生成 Markdown 或 JSON 报告。
- 使用 `changed-files-test-map` 根据 Git 工作区或两个提交之间的文件改动查找相关测试，并可按文件筛选或导出 Markdown 报告。
- 使用 `history file` 按路径查看 Git 提交时间、作者、说明和代码差异；也可生成离线报告，并用 `history view` 浏览文件、Python 类或函数的演进时间线。
- 使用 `git-ownership` 按日期汇总目录贡献者、提交数和最近提交时间，可限定仓库子路径并生成离线 HTML 排行报告。
- 使用 `churn` 按提交范围或日期统计变更最频繁的文件，快速定位需要重点审阅的代码区域，并导出 Markdown 报告。
- 使用 `api-diff` 比较本地 Git 仓库中两个版本的公开函数和类，查看新增、删除及签名变化，并导出 Markdown 报告。
- 使用 `module-reference` 为指定 Python 模块生成中文接口速查页，集中查看公开类、函数、参数和可跳转的源码位置。
- 使用 `config-usage` 静态查询 Python 环境变量的读取位置与源码默认值，也可列出项目识别到的变量。
- 使用 `change-impact` 读取 Git 差异，按符号汇总变更和调用者，并导出带源码行号定位的离线 HTML 报告。
- 使用 `todo-browser` 从现有代码索引集中浏览 `TODO`、`FIXME`、`HACK` 等待办注释；可按标记、路径和关键词筛选，在 `serve` 页面查看上下文并跳到源码，也可导出 Markdown 清单。

## 适用范围与限制

Atlas 适合在本机快速阅读代码、浏览模块关系，以及根据 Git 差异整理静态影响范围。当前索引和调用关系以 Python 源码为主；模块依赖图还支持 Python 和 Rust 的源码目录。路由、配置、待办标记和数据库模型等报告同样来自静态扫描。

分析结果不等同于运行时追踪：反射、动态导入、插件注册、复杂的方法派发和其他只能在运行时确定的关系可能无法解析，结果会标记为未解析或省略。即使关系标记为 `resolved=true`，也应结合 `confidence` 判断：`static` 是静态规则确认的匹配，`heuristic` 是启发式候选，都不是运行时执行证据；`unresolved` 则表示尚未解析出目标。索引只覆盖传给 `scan` 的项目目录；项目外部依赖不会自动变成项目源码索引。源码或 Git 版本变化后，应重新扫描或更新增量索引。

## 安装与快速开始

### 安装并从项目目录外运行

需要 Python 3.10 或更新版本和 Git。以下命令在 macOS 或 Linux 上从源码安装 Atlas；虚拟环境、安装临时文件和后续示例输出均放在系统临时目录，不需要修改系统 Python：

```sh
git clone https://github.com/zhyzx35607/codebase-atlas.git
cd codebase-atlas
export TMPDIR="${TMPDIR:-/tmp}"
ATLAS_DEMO_DIR=$(mktemp -d "$TMPDIR/atlas-demo.XXXXXX")
python3 -m venv "$ATLAS_DEMO_DIR/venv"
. "$ATLAS_DEMO_DIR/venv/bin/activate"
python -m pip install --no-cache-dir .
atlas --version
```

已有源码时，可跳过 `git clone`，从仓库根目录的 `export TMPDIR` 开始运行。设置目标仓库的绝对路径后，扫描、概览和影响查询都可以从任意工作目录运行。将示例文件路径替换为目标仓库中存在的源码文件相对路径：

```sh
cd "$TMPDIR"
REPO="/path/to/我的 项目"
INDEX="$ATLAS_DEMO_DIR/我的 项目索引"
atlas scan "$REPO" --out "$INDEX"
atlas module-guide "$REPO" --output "$ATLAS_DEMO_DIR/我的 项目模块导览.md"
atlas change-module-impact --repo "$REPO" --atlas "$INDEX" \
  --file "src/服务 层/用户服务.py" --format markdown \
  --out "$ATLAS_DEMO_DIR/我的 项目模块影响.md"
atlas change-impact-query --repo "$REPO" --atlas "$INDEX" \
  --file "src/服务 层/用户服务.py" \
  --markdown "$ATLAS_DEMO_DIR/我的 文件影响查询.md"
```

新终端需要用实际临时目录路径重新激活环境，例如 `. /tmp/atlas-demo.XXXXXX/venv/bin/activate`；请将 `XXXXXX` 替换为创建时的值。临时目录被清理后，重新执行安装步骤即可。

### 在新机器上安装

以下步骤适用于 macOS 和 Linux。示例需要 Git 2.28 或更新版本。在 Debian 或 Ubuntu 上可运行 `sudo apt update && sudo apt install -y git curl`。在 macOS 上可运行 `xcode-select --install` 安装 Git，并使用系统自带的 `curl`。

通过 Git 获取源码。已有源码时，直接进入包含 `pyproject.toml` 和 `uv.lock` 的仓库根目录。

```sh
git clone https://github.com/zhyzx35607/codebase-atlas.git codebase-atlas
cd codebase-atlas
```

如果本机已经安装 uv，可以在干净环境中直接同步项目和开发依赖。显式设置虚拟环境、缓存和 Python 下载目录，避免 uv 在仓库根目录创建 `.venv` 或使用主目录缓存。激活后即可直接运行内置示例中的 `atlas` 命令。

```sh
export TMPDIR="${TMPDIR:-/tmp}"
ATLAS_DEMO_DIR=$(mktemp -d "$TMPDIR/atlas-demo.XXXXXX")
export UV_PROJECT_ENVIRONMENT="$ATLAS_DEMO_DIR/venv"
export UV_CACHE_DIR="$ATLAS_DEMO_DIR/uv-cache"
export UV_PYTHON_INSTALL_DIR="$ATLAS_DEMO_DIR/python"
uv sync --frozen --dev
. "$UV_PROJECT_ENVIRONMENT/bin/activate"
atlas --version
```

如果还没有 uv，先按照下面的命令安装到临时目录，再同步项目和开发依赖。临时目录便于试用，删除该目录即可清理 uv、Python、缓存和虚拟环境。

项目需要 Python 3.10 或更新版本。下面用 uv 安装 Python 3.12，并按 `uv.lock` 安装项目和开发依赖。工具、虚拟环境和缓存放在系统临时目录中。[uv 安装文档](https://docs.astral.sh/uv/getting-started/installation/)

```sh
export TMPDIR="${TMPDIR:-/tmp}"
ATLAS_DEMO_DIR=$(mktemp -d "$TMPDIR/atlas-demo.XXXXXX")
curl -fsSL https://astral.sh/uv/install.sh | env UV_UNMANAGED_INSTALL="$ATLAS_DEMO_DIR/bin" sh
export PATH="$ATLAS_DEMO_DIR/bin:$PATH"
export UV_CACHE_DIR="$ATLAS_DEMO_DIR/uv-cache"
export UV_PYTHON_INSTALL_DIR="$ATLAS_DEMO_DIR/python"
export UV_PROJECT_ENVIRONMENT="$ATLAS_DEMO_DIR/venv"
uv python install --no-bin 3.12
uv sync --frozen --dev --python 3.12
. "$UV_PROJECT_ENVIRONMENT/bin/activate"
atlas --version
```

### 已有 Python 时使用 pip 安装

如果本机已有 Python 3.10 或更新版本，也可以在克隆后的仓库根目录使用标准虚拟环境安装，无需另装 uv。下面的安装方式与上面的 uv 方式任选其一；`atlas` 和 `codebase-atlas` 是等价的命令入口。

```sh
export TMPDIR="${TMPDIR:-/tmp}"
ATLAS_DEMO_DIR=$(mktemp -d "$TMPDIR/atlas-demo.XXXXXX")
python3 -m venv "$ATLAS_DEMO_DIR/venv"
. "$ATLAS_DEMO_DIR/venv/bin/activate"
python -m pip install --no-cache-dir .
atlas --version
```

后续以 `uv run atlas` 开头的示例，在已激活上述虚拟环境时可直接写成 `atlas`，`uv run python` 同理可改为 `python`；无需再运行 `uv sync`。若选择继续用 uv，请保留上面设置的 `UV_PROJECT_ENVIRONMENT`、`UV_CACHE_DIR` 和 `UV_PYTHON_INSTALL_DIR`。更换终端后，请用安装时记录的实际路径重新激活环境，例如 `. "/path/to/atlas-demo/venv/bin/activate"`，再运行 `command -v atlas` 和 `atlas --version` 确认命令来自该环境。继续使用 uv 时，先恢复上面记录的环境变量，再在仓库根目录运行 `uv run atlas --version`。如果提示找不到 `atlas`，先确认已激活安装环境且其 `bin` 目录位于 `PATH`；入口未找到时无需重新扫描项目。

### 构建依赖与网络不可用时恢复

仓库使用内置的 `build_backend.py` 生成 wheel 和 sdist，构建阶段不需要下载 `hatchling` 等外部构建依赖。Python 3.11 及更新版本自带 `tomllib`，运行时不需要 `tomli`。Python 3.10 仍需要 `tomli>=2`。在完全离线的 Python 3.10 环境中，请提前准备匹配版本的 `tomli` wheel，或使用 Python 3.11 及更新版本。

源码已经在本机且使用 Python 3.11 及更新版本时，可以使用以下命令关闭构建隔离和索引访问并直接安装。

```sh
python -m pip install --no-build-isolation --no-index --no-deps .
```

需要同时支持 Python 3.10 或希望把依赖集中准备时，可在联网机器上创建 wheelhouse，再将整个目录带到离线机器。可以执行以下命令。

```sh
WHEELHOUSE="${TMPDIR:-/tmp}/atlas-wheelhouse"
mkdir -p "$WHEELHOUSE"
python -m pip wheel --no-build-isolation --wheel-dir "$WHEELHOUSE" .
python -m pip install --no-index --find-links "$WHEELHOUSE" \
  "$WHEELHOUSE"/codebase_atlas-*.whl
```

在 Python 3.10 上确认 wheelhouse 中包含匹配版本的 `tomli`。如果使用 uv，`uv sync --frozen --dev` 仍可能需要下载 `uv.lock` 中的 `pytest`、`ruff`、Python 3.10 下的 `tomli` 或缺少的 Python 解释器。缓存不完整时，`uv sync --offline --dev` 只会禁止联网，不能补齐缺失缓存。联网机器应在相同的 `UV_CACHE_DIR` 和 `UV_PYTHON_INSTALL_DIR` 下先执行 `uv sync --frozen --dev`，再将缓存和需要的 Python 安装目录带到离线环境，恢复相同的 `UV_*` 环境变量后重试。网络恢复后可直接重新运行 `uv sync --frozen --dev`，无需删除源码或已有索引。

### 一键运行内置示例

安装后在同一终端、仓库根目录运行以下命令，为自带的图书馆项目建立索引，查询定义和源码内容、导出 JSON 与 HTML，再启动本地阅读页。示例输出放在临时目录中，不会改动示例源码。

```sh
ATLAS_DEMO_DIR=${ATLAS_DEMO_DIR:-$(mktemp -d "${TMPDIR:-/tmp}/atlas-demo.XXXXXX")}
atlas scan examples/reading_tours/project --out "$ATLAS_DEMO_DIR/index"
atlas search Library --atlas "$ATLAS_DEMO_DIR/index" --kind class
atlas search 'keyword.lower()' --atlas "$ATLAS_DEMO_DIR/index" --mode text --path reading_app.py --language python --context 2
atlas search load_library --atlas "$ATLAS_DEMO_DIR/index" --kind function --format json --output "$ATLAS_DEMO_DIR/search.json"
atlas search load_library --atlas "$ATLAS_DEMO_DIR/index" --kind function --format html --output "$ATLAS_DEMO_DIR/search.html"
atlas symbol-usage load_library --atlas "$ATLAS_DEMO_DIR/index" --output "$ATLAS_DEMO_DIR/load-library-usage.md"
atlas serve "$ATLAS_DEMO_DIR/index"
```

搜索 JSON 保存为 `$ATLAS_DEMO_DIR/search.json`；`$ATLAS_DEMO_DIR/search.html` 是可直接用浏览器打开的独立报告，无需启动服务。符号引用清单保存为 `$ATLAS_DEMO_DIR/load-library-usage.md`。最后一条命令启动完整阅读页，打开终端显示的地址，默认是 `http://127.0.0.1:8000`；搜索 `Library` 或 `load_library`，点击结果查看定义和源码。按 `Ctrl+C` 停止服务。端口已被占用时，可给 `serve` 加上 `--port 8001`。[源码阅读路线示例](examples/reading_tours/README.md)

### 用真实源码执行分析

在仓库根目录运行以下命令，扫描 Codebase Atlas 自身的 Python 源码，并生成符号搜索、模块概览、依赖图和架构报告。索引和报告写入系统临时目录。`search` 和 `module-overview` 使用 `scan` 生成的索引，`dependency-map` 和 `architecture-report` 直接分析项目目录。

```sh
ATLAS_ANALYSIS_DIR=$(mktemp -d "${TMPDIR:-/tmp}/atlas-analysis.XXXXXX")
uv run atlas scan . --out "$ATLAS_ANALYSIS_DIR/index"
uv run atlas search main --atlas "$ATLAS_ANALYSIS_DIR/index" --kind function --path src/codebase_atlas
uv run atlas module-overview --atlas "$ATLAS_ANALYSIS_DIR/index" \
  --output "$ATLAS_ANALYSIS_DIR/module-overview.md"
uv run atlas dependency-map . --format mermaid \
  --out "$ATLAS_ANALYSIS_DIR/dependency-map.mmd"
uv run atlas architecture-report . \
  --html "$ATLAS_ANALYSIS_DIR/architecture-report.html"
```

搜索结果会列出 `src/codebase_atlas` 中 `main` 函数的定义位置。`module-overview.md`、`dependency-map.mmd` 和 `architecture-report.html` 分别是模块概览、可编辑的 Mermaid 依赖图和离线架构报告。分析其他项目时，将 `.` 换成项目目录，并将 `main` 换成该项目中已有的函数名。`scan --out` 和读取该索引的命令的 `--atlas` 使用同一个索引目录。

### 分析自己的项目

在本仓库根目录运行以下命令，为待分析项目建立索引并查询符号。先将 `PROJECT` 设置为待分析项目根目录，将 `INDEX` 设置为索引输出目录。再把 `ActualSymbol` 替换为项目中已有的函数、类或方法名，并把 `src/module.py` 替换为源码修改文件相对于项目根目录的路径。源码修改后运行增量刷新，再执行同一条搜索即可查看最新结果。最后一条 `serve` 命令会以前台方式启动本地浏览器服务。

```sh
PROJECT=/path/to/project
INDEX=/path/to/project-atlas
uv run atlas scan "$PROJECT" --out "$INDEX"
uv run atlas search ActualSymbol --atlas "$INDEX" --kind function
uv run atlas incremental-index "$PROJECT" --atlas "$INDEX" --path src/module.py
uv run atlas search ActualSymbol --atlas "$INDEX" --kind function
uv run atlas graph --root "$PROJECT"
uv run atlas dependency-map "$PROJECT" --format mermaid --out /tmp/dependency-map.mmd
uv run atlas dependency-map "$PROJECT" --html /tmp/dependency-map.html
uv run atlas serve "$INDEX"
```

打开 `serve` 打印的本地地址，搜索函数或路由并选择结果即可查看源码。`graph` 会在项目的 `.atlas/` 目录生成 JSON 数据和可离线打开的 HTML 图谱。依赖和影响分析会显示直接导入者与已解析的调用者；无法静态确认的引用会单独标注。

### 路径、索引与未找到提示

- `scan PROJECT --out INDEX` 中的 `PROJECT` 必须是存在的项目目录；`INDEX` 是写入 `index.json` 等文件的索引目录。`--out` 不会把源码复制到其他位置。
- `search`、`callers`、`incremental-index` 和 `affected` 的 `--atlas` 可以指向索引目录，也可以直接指向其中的 `index.json`；请让它与首次 `scan --out` 使用同一个位置。这些命令省略 `--atlas` 时默认读取当前目录下的 `.atlas`。`serve INDEX` 则把索引目录作为位置参数传入，只接受目录，不使用 `--atlas`。
- `symbol-calls PROJECT` 直接扫描项目源码，不读取已有的 `.atlas` 索引；可用 `--symbol NAME` 按函数查询，或用 `--file PATH --line N` 按文件位置查询。
- 结果中的源码路径通常相对于扫描项目根目录，而不是执行命令时的当前目录。例如扫描 `/work/shop` 后，结果里的 `src/cart.py` 指的是 `/work/shop/src/cart.py`。
- “未找到符号/文件”表示索引已经读到，但查询没有匹配项；“索引不存在”或“找不到路径”通常表示路径拼写错误、当前工作目录不对，或 `scan --out` 与 `search --atlas` 指向了不同位置。
- 修改源码后，重新运行 `scan`，或对已有索引运行 `incremental-index PROJECT --atlas INDEX`，再查询最新结果。报告的输出路径应位于存在且可写的目录中；需要时先创建父目录。

如果只想快速确认变更影响功能已经可用，可运行仓库附带的端到端冒烟脚本。脚本会在临时目录创建 Git 仓库和真实提交，再调用 CLI 检查改动、无改动及无法定位到代码符号的提示，不使用 Mock：

```sh
python scripts/smoke_change_impact.py
```

`change-impact` 在工作区没有差异时会提示“没有发现差异文件。”；有差异但未能从变更行定位到函数或模块时，会提示“未在差异行中发现可定位的函数或模块符号。”。可结合报告中的差异文件路径确认这类文件是否属于 Atlas 可解析的源码范围。

## 根据 Python traceback 定位源码

`codebase-atlas traceback <堆栈文件> --source-root <目录> [--format terminal|markdown] [--output <文件>]` 读取标准 Python traceback，将其中的文件路径和行号映射到指定目录内的源码。输出按堆栈中的调用顺序排列；递归等情况产生的重复帧会分别保留，不会合并。最后一帧会标注为最终报错帧；可读取源码的每一帧都会标记其对应的源码行，便于先查看故障点，再沿调用帧阅读上下文。

仅支持带标准 `Traceback (most recent call last):` 头部的 Python traceback；只保留文本中显式出现的重复帧，不猜测展开 Python 自行折叠的帧。`ExceptionGroup` 树形堆栈和无标准头部的独立 `SyntaxError` 不在支持范围内。

帧中的绝对路径按原路径定位，相对路径则相对于 `--source-root` 解析；只读取解析后位于该目录内的源码，不按文件名搜索，也不会把其他机器的绝对路径自动重映射到本机。文件缺失或超出目录范围的帧仍会保留，并给出中文原因说明。

默认格式为 `terminal`，省略 `--output` 时直接输出到终端；指定 `--output` 后会自动创建父目录，并将报告写入新文件，不会覆盖任何已有文件（包括堆栈或源码文件）。命令参数中的堆栈文件、`--source-root` 和 `--output` 若使用相对路径，均相对于当前工作目录；只有堆栈内部的相对源码路径才基于 `--source-root` 解析。

成功生成报告时退出码为 `0`。个别源码不可读取、源码行号越界或未识别到标准帧时，会在报告中给出中文提示，仍返回 `0`；参数错误、堆栈文件无法读取、源码根目录无效、报告文件已存在或无法创建时返回 `2`。

命令仅在本地读取堆栈文件和允许范围内的源码，不执行堆栈内容或项目代码，也不会上传源码；不需要模型 API 密钥、外部服务或预先建立的 Atlas 索引。先按“安装与快速开始”完成安装并激活虚拟环境，确认 `python` 为 Python 3.10 或更新版本，且 `command -v codebase-atlas` 能找到命令，然后可在任意目录复制运行下面整段示例。它在临时目录创建源码文件，运行 Python 捕获真实异常，再分别查看终端结果和 Markdown 阅读清单。递归深度为 2，会保留重复帧而不触发 Python 的重复帧折叠：

```sh
TRACEBACK_DEMO_DIR=$(mktemp -d "${TMPDIR:-/tmp}/atlas-traceback.XXXXXX")
mkdir -p "$TRACEBACK_DEMO_DIR/project"
cat > "$TRACEBACK_DEMO_DIR/project/demo.py" <<'PY'
def descend(depth):
    if depth > 0:
        return descend(depth - 1)
    return 1 / 0

descend(2)
PY
if python "$TRACEBACK_DEMO_DIR/project/demo.py" 2> "$TRACEBACK_DEMO_DIR/traceback.txt"; then
  printf '%s\n' '示例应产生 ZeroDivisionError，请检查 demo.py。' >&2
fi

codebase-atlas traceback "$TRACEBACK_DEMO_DIR/traceback.txt" \
  --source-root "$TRACEBACK_DEMO_DIR/project" --format terminal
codebase-atlas traceback "$TRACEBACK_DEMO_DIR/traceback.txt" \
  --source-root "$TRACEBACK_DEMO_DIR/project" --format markdown \
  --output "$TRACEBACK_DEMO_DIR/traceback-reading-list.md"
cat "$TRACEBACK_DEMO_DIR/traceback-reading-list.md"
```

终端会按原始顺序展示调用帧、标记每帧对应的源码行，并标注最终报错帧；Markdown 版本保存在 `$TRACEBACK_DEMO_DIR/traceback-reading-list.md`，可以继续附在问题记录或代码评审中。只有生成样例堆栈的 `python` 命令会执行示例源码；`codebase-atlas traceback` 本身从不执行源码或堆栈内容。

## 冷启动与增量索引

第一次为项目建立浏览器索引时使用 `scan`。它会读取项目源码，并将完整索引写入 `--out` 指定的目录。源码新增、修改或删除后，运行 `incremental-index` 更新这个已有索引。Atlas 根据保存的源码内容指纹判断哪些文件需要重新解析，移除已删除文件，再更新依赖关系；Git 版本和状态会作为索引上下文记录，不用于判断文件是否变化。

```sh
uv run atlas scan /path/to/project --out /path/to/project/.atlas
uv run atlas incremental-index /path/to/project --atlas /path/to/project/.atlas
```

日常迭代时，可用一个或多个 `--path` 将扫描和删除同步限制在项目内的目录或源文件。路径相对于 `PROJECT`；也可传入项目内的绝对路径。范围外的已有索引记录会保留，范围外的新增、修改和删除会在后续全项目刷新或对应路径刷新时同步。`--force` 同样只强制重解析所选范围。

```sh
uv run atlas incremental-index /path/to/project --atlas /path/to/project/.atlas --path src
uv run atlas incremental-index /path/to/project --atlas /path/to/project/.atlas --path src/cart.py --path tests
uv run atlas incremental-index /path/to/project --atlas /path/to/project/.atlas --path src --format json
```

`PROJECT` 是待扫描项目的根目录；`--atlas` 指定首次扫描生成的索引目录，也可以指定其中的 `index.json`。例如，源码变更后可直接把索引文件路径传给增量更新和影响查询：

```sh
uv run atlas incremental-index /path/to/project --atlas /path/to/project/.atlas/index.json
uv run atlas affected /path/to/project --atlas /path/to/project/.atlas/index.json --format json
```

需要重新解析项目中的所有源文件时，可在增量命令中加上 `--force`：

```sh
uv run atlas incremental-index /path/to/project --atlas /path/to/project/.atlas --force
```

增量命令会输出 `updated`、`skipped`、`failed` 和 `deleted` 的摘要，并逐行列出本次变化文件。索引会保存这些计数，以及 `changed_files`、`git_revision` 和 `last_incremental_update`。`changed_files` 是相对路径列表；`changed_file_details` 另存每个路径的状态（`added`、`modified` 或 `deleted`），供后续影响查询使用。没有变化的文件会计入 `skipped`，因此可以安全地重复运行命令。

增量命令默认输出简体中文文本；`--format json` 输出 `codebase-atlas.incremental-index.v1` 格式，摘要位于 `data` 中，可供脚本读取。随后可继续使用 `search`、`callers` 或 `affected` 查询刷新后的索引。

单个文件解析失败时，Atlas 不会用不完整解析结果覆盖已有的有效记录。已有文件继续使用上一次成功解析的记录，失败路径会列入 `failed`；新增文件会保留解析错误记录并列入 `failed`。修复源码后再次运行同一条 `incremental-index` 命令即可重试，其他文件的成功更新和删除记录仍会保留。

## 查询最近受影响的文件和符号

`affected` 根据增量索引摘要列出最近发生变化的文件，以及这些文件中可解析的符号、类型和源码行号。终端格式适合快速查看，JSON 格式便于脚本或评审工具继续处理。

```sh
uv run atlas affected /path/to/project --atlas /path/to/project/.atlas
uv run atlas affected /path/to/project --atlas /path/to/project/.atlas --format json
```

JSON 结果包含项目路径、`changed_files` 和 `symbols`，解析失败的文件会列在 `failed_files`。每个文件记录相对路径及变化状态；每个符号记录 `id`、限定名、类型、相对路径和定义行号。查询直接读取现有索引中的增量摘要，不会修改索引。

仓库附带的真实 Git 冒烟脚本会创建临时项目，依次执行首次扫描、增量更新和 `affected --format json`，并检查变更文件、受影响符号和源码行号：

```sh
uv run python scripts/smoke_incremental_index.py
```

`smoke_incremental_index_refresh.py` 会通过真实 CLI 验证限定目录刷新、范围外记录保留、完整刷新同步，以及新增、修改、删除后的 JSON 查询结果：

```sh
uv run python scripts/smoke_incremental_index_refresh.py
```

## 模糊搜索函数、类、方法和文件

`atlas search` 从已有索引中查找定义或源码内容，不会自动扫描项目。默认 `--mode symbol` 按名称片段或按顺序出现的几个字符模糊匹配符号、文件；搜索不区分大小写，并优先显示完整匹配和连续片段匹配。符号模式查询名称、限定名和项目相对路径；需要搜索函数体、注释或字符串时，使用 `--mode text`。

```sh
atlas search QUERY --atlas INDEX --mode symbol --format text
atlas search QUERY --atlas INDEX --mode text --path '*.py' --language python --context 2
```

默认使用适合终端阅读的文本格式。指定 `--format json` 可导出供脚本处理的数据，指定 `--format html` 可生成独立离线报告；`--output PATH` 将所选格式写入文件，省略时输出到终端。

### 终端搜索与类型筛选

先运行 `atlas scan PROJECT --out INDEX` 建立索引，再将同一个 `INDEX` 传给 `search --atlas`。以下命令可直接在本仓库根目录运行，分别查询示例中的函数和类：

```sh
uv run atlas scan examples/reading_tours/project --out .atlas
uv run atlas search load_library --atlas .atlas --kind function
uv run atlas search Library --atlas .atlas --kind class
```

每项终端结果显示类型、限定名、项目相对路径和定义行号；函数、类和方法的结果默认附上带真实源码行号的定义片段，便于不离开终端就确认是否找到目标。路径相对于被扫描的项目根目录，而不是执行命令时所在的目录。若索引中没有对应源码片段，命令会给出提示。例如，查询 `load_library` 的输出为：

```text
函数  load_library  reading_app.py:14
  14 | def load_library(path: str) -> Library:
  15 |     """读取文本文件中的书名，并构造可查询的图书馆。"""
  16 |     with open(path, encoding="utf-8") as source:
  17 |         books = [line.strip() for line in source if line.strip()]
  18 |     return Library(books)
```

若项目中有多个同名函数或类，搜索结果会分别列出每个定义。可以通过限定名、项目相对路径和定义行号确认目标。之后将路径和行号交给 `callers --file` 与 `--line`，即可精确选择该定义。

| 参数 | 用法与默认值 |
| --- | --- |
| `QUERY` | 必填且不能为空；符号模式接受名称片段、限定名、路径或字符序列；文本模式查询源码内容。 |
| `--atlas INDEX` | 索引目录或 `index.json` 文件；默认读取当前目录下的 `.atlas`。 |
| `--mode symbol\|text` | `symbol` 模糊查找定义与文件；`text` 搜索源码内容，默认 `symbol`。 |
| `--kind TYPE` | 限制结果类型：`class`（类）、`function`（函数）、`method`（方法）、`file`（文件）；也接受对应中文名称，省略则搜索全部类型。 |
| `--path PATH` | 按项目相对路径的子串或 glob 模式筛选，例如 `src/`、`'*.py'`、`'rust/src/*.rs'`。通配模式应加引号，避免被 shell 提前展开。 |
| `--language python\|rust` | 按语言筛选；也接受 `py`、`rs` 别名，省略则搜索全部已索引语言。 |
| `--context N` | 显示命中行前后各 `N` 行上下文，必须是非负整数；`0` 仅保留命中行。 |
| `--limit N` | 最多显示的结果数，默认 `20`，必须是正整数。 |
| `--format text\|json\|html` | 选择终端文本、JSON 或独立 HTML 报告，默认 `text`。 |
| `--output PATH` | 将所选格式的结果写入文件；省略时输出到终端。 |

同一索引还可以用于模糊匹配、方法筛选和文件查询：

```sh
uv run atlas search ldlbry --atlas .atlas --kind function --limit 5
uv run atlas search find --atlas .atlas --kind 方法
uv run atlas search reading_app.py --atlas .atlas/index.json --kind file
```

默认终端结果最多显示 12 行源码，较长定义会提示片段已截断；未请求上下文扩展时，JSON 保留索引记录中的完整 `source` 字段。搜索不会导入或执行被扫描的 Python 文件，也不需要编译 Rust 项目。

### 全文搜索与路径、语言筛选

符号搜索适合“定义在哪里”；文本搜索适合“这段代码在哪里”。以下命令仍使用前面建立的图书馆索引，在函数体中查找 `keyword.lower()`，限制为 Python 文件，并显示命中行附近的上下文：

```sh
uv run atlas search 'keyword.lower()' --atlas .atlas --mode text --path '*.py' --language python --context 2
uv run atlas search 'keyword.lower()' --atlas .atlas --mode text --path reading_app.py --language py --context 0
```

结果保留项目相对路径与实际命中行号，便于定位源码；能够定位所属定义时，还会给出相关符号。`--path`、`--language` 可组合使用，也可用于默认的符号模式。筛选后没有命中会正常返回空结果，不会自动改成全项目搜索。

仓库另有同时包含 Python 和 Rust 的示例，可从仓库根目录运行：

```sh
uv run atlas scan examples/impact_report/sample_app --out .atlas-polyglot
uv run atlas search apply_discount --atlas .atlas-polyglot --language rust --path 'rust/src/*.rs'
uv run atlas search 'total / 10' --atlas .atlas-polyglot --mode text --language rs --path 'rust/src/*.rs' --context 1
```

搜索基于扫描时保存的源码快照。修改文件后，应重新运行 `scan` 或 `incremental-index`，而不是把旧索引的行号当作当前磁盘文件的位置。

### 导出 JSON 供脚本使用

JSON 报告采用带版本标识的固定外层结构：`schema` 固定为 `codebase-atlas.symbol-search.v1`，`data` 保存查询数据。不显式启用新搜索选项时，保持既有符号查询格式：`data` 包含原始查询词 `query`、类型筛选 `kind`（未筛选时为 `null`）和按相关度排列的 `results`。每个结果包含 `id`（索引标识）、`name`（符号或文件名）、`qualname`（限定名或模块名）、`kind`（机器可读类型）、`type`（中文显示名称）、`path`（相对于项目根目录）、`line`（从 1 开始）、`source`（索引中的源码片段，不可用时为空字符串）和 `score`（匹配分数，越小越靠前）。没有匹配项时，JSON 仍保留相同结构，`results` 为空数组。

显式使用文本模式、路径或语言筛选、上下文选项时，报告还会携带相应的查询条件、语言、上下文与相关符号等扩展信息；原有路径与命中行号仍可用于跳转。已有脚本若只需要旧版符号结果，可继续省略这些新选项。

以下本地示例先为仓库自带的图书馆项目建立索引，再将函数查询结果保存为 JSON 文件，并用 Python 格式化查看。命令均从仓库根目录运行：

```sh
uv run atlas scan examples/reading_tours/project --out .atlas
uv run atlas search load_library --atlas .atlas --kind function --format json --output .atlas/search.json
uv run python -m json.tool .atlas/search.json
uv run atlas search 'keyword.lower()' --atlas .atlas --mode text --language python --context 2 --format json --output .atlas/text-search.json
```

也可以省略 `--output`，将标准输出直接交给下游程序。下面的命令只打印匹配定义的项目相对路径与行号：

```sh
uv run atlas search load_library --atlas .atlas --kind function --format json |
  uv run python -c 'import json, sys; report = json.load(sys.stdin); print("\n".join("{}:{}".format(item["path"], item["line"]) for item in report["data"]["results"]))'
```

未命中时，文本格式会明确提示没有找到匹配的符号或文件；JSON 格式则在 `data.results` 中返回空数组。若提示索引不存在，请先检查 `scan --out` 与 `search --atlas` 是否指向同一位置；源码修改后，应重新扫描或运行 `incremental-index` 更新索引，再查询最新定义。

### 导出 HTML 离线报告

为单次查询生成可独立打开的 HTML 文件，不必运行 `serve`，也不需要复制完整的索引目录：

```sh
uv run atlas search load_library --atlas .atlas --kind function --format html --output .atlas/search.html
uv run atlas search 'keyword.lower()' --atlas .atlas --mode text --language python --context 2 --format html --output .atlas/text-search.html
```

直接用浏览器打开生成的 `.html` 文件。报告内嵌样式和源码片段，无需联网；点击结果的路径与行号可跳到报告中的对应源码行，行号自身也是可定位的锚点。同名符号会保留各自的路径和行号，不会合并。若报告提供“打开本机源码”链接，其目标依赖扫描项目仍位于原路径；浏览器可能限制本地文件跳转，不影响报告内的片段阅读。

独立报告是本次查询的结果快照，不会重新扫描或自动更新。报告含有源码片段，请按项目源码的保密级别保存和分享。若需要交互式浏览完整索引和更多符号，使用下面的 HTML 阅读页。

### 在 HTML 阅读页中搜索并跳转源码

`scan` 除了生成 `index.json`，还会把 HTML 阅读页和所需的 JavaScript、样式文件写入同一个索引目录。保留整个目录，通过 `serve` 打开，不要只复制或直接双击其中的 `index.html`：阅读页需要通过本地 HTTP 读取索引。

```sh
uv run atlas scan examples/reading_tours/project --out .atlas
uv run atlas serve .atlas --host 127.0.0.1 --port 8000
```

打开 `http://127.0.0.1:8000`，在左侧搜索框中输入 `load_library`、`Library` 或 `ldlbry`，再用“符号类型”选择函数、类、方法或文件。每条结果显示类型、项目相对路径和行号；点击函数、类或方法会打开符号详情及带行号的定义源码，点击文件结果可打开对应文件的源码位置。同名定义分别列出，可以根据路径辨认目标。

HTML 阅读页与命令行使用同一个本地索引，无需将源码发送到在线服务。`serve` 默认只监听本机地址；索引包含源码片段，不要将索引目录发布到公开站点。服务在前台运行，按 `Ctrl+C` 停止；端口冲突时改用 `--port 8001`。这里的完整阅读页需要 `scan` 与 `serve`；前面由 `search --format html` 导出的独立报告则可以直接打开。

### 验证搜索流程

只验证符号搜索流程时，可从源码仓库直接运行以下冒烟脚本。脚本在临时目录创建真实 Python 示例，通过正式 CLI 建立索引，检查函数、类查询以及无匹配提示：

```sh
uv run python scripts/smoke_symbol_search.py
```

仓库级端到端烟测会从实际源码建立索引，执行 CLI 搜索，并通过本地 HTTP 服务验证阅读页的源码导航；运行 `uv run pytest -q tests/test_symbol_search_smoke.py` 即可复查，全程使用真实索引而不依赖 Mock。

## 搜索符号定义并查看调用位置

`atlas symbol-query QUERY --atlas INDEX` 在已有索引中进行不区分大小写的模糊搜索，并显示符号限定名、项目相对路径、定义行号、语言和源码片段。添加 `--exact` 可改为区分大小写地完整匹配符号名称、限定名、`module.qualname` 或符号 ID；添加 `--path` 可按项目相对路径片段或 glob 筛选，便于区分同名定义。添加 `--calls` 后，每项定义还会显示按符号 ID 关联的已静态解析的直接调用位置，包括调用者限定名、文件、行号和调用代码片段。该命令不会扫描项目，需先用 `scan` 建立索引。

### 跨 Python 与 Rust 查找

`examples/symbol_lookup/project/` 在 Python 与 Rust 文件中分别定义了 `calculate_total`。扫描该示例后，精确查询会同时列出两个定义；文本结果标注语言，JSON 每项结果提供 `path`、`line` 和 `language`：

```sh
uv run atlas scan examples/symbol_lookup/project --out .atlas
uv run atlas symbol-query calculate_total --atlas .atlas --kind function --exact
uv run atlas symbol-query calculate_total --atlas .atlas --kind function --exact --format json
uv run atlas symbol-query missing_symbol --atlas .atlas --exact
uv run python scripts/smoke_atlas_symbol_lookup.py
```

烟测会通过正式 CLI 建立临时索引，验证 Python 和 Rust 定义的路径、行号、语言，以及无匹配提示；临时索引会在结束后清理。

在仓库根目录运行以下示例；示例项目中的 `sample_store.pricing` 和 `sample_store.reporting` 各有一个 `calculate_discount` 定义：

```sh
uv run atlas scan examples/callers/project --out .atlas
uv run atlas symbol-query calculate_discount --atlas .atlas --kind function
uv run atlas symbol-query sample_store.pricing.calculate_discount --atlas .atlas --exact
uv run atlas symbol-query calculate_discount --atlas .atlas --exact --path sample_store/pricing.py
uv run atlas symbol-query calculate_discount --atlas .atlas --kind function --exact --calls
uv run atlas symbol-query calculate_discount --atlas .atlas --kind function --exact --calls --format json
uv run atlas symbol-query missing_symbol --atlas .atlas --exact
```

精确查询短名 `calculate_discount` 会分别列出两个同名定义，显示 `匹配数量：2`；完整限定名或 `--path` 可将结果缩小到一个。文本结果通过 `sample_store.pricing.calculate_discount`、`sample_store/pricing.py:4` 和对应源码片段定位定义；另一个同名结果会显示 `sample_store.reporting.calculate_discount` 及其路径和行号。`--calls` 会为定价函数显示 `sample_store/checkout.py:8` 中已静态解析到该符号 ID 的直接调用。每项定义后的“调用位置”数量统计源码调用位置数，而非运行时执行次数；未解析的调用不会计入。

JSON 输出采用 `codebase-atlas.symbol-query.v1` 格式，`data` 中包含查询词、类型筛选、路径筛选、是否精确匹配、是否查询了调用位置、调用范围标记 `call_scope`、筛选后的总匹配数 `match_count`，以及按定义区分的 `results`。`match_count` 在应用 `--limit` 前统计；匹配数超过上限时，文本会注明当前显示数量。每个结果保留符号 ID、限定名、路径和定义行号；`calls` 数组列出该定义的调用位置，未使用 `--calls` 时为空。

最后一条命令会输出 `没有找到与“missing_symbol”匹配的符号或文件。`，退出码为 `0`，表示查询成功但没有匹配结果。

运行 `uv run python scripts/smoke_symbol_lookup.py` 可在临时 Git 仓库中通过真实 CLI 验证精确命中、多个调用位置及无匹配提示；临时项目和索引会在脚本结束时清理。

## 查询符号引用并导出 Markdown

`atlas symbol-usage SYMBOL --atlas INDEX [--output PATH]` 从已有索引中查询函数、类或方法，生成 Markdown 报告。先用 `scan` 建立索引，之后查询时必须传入索引目录或其中的 `index.json`；该命令不会自行扫描项目。`SYMBOL` 可填写符号名称、限定名或索引中的符号 ID；名称有歧义时可改用限定名或 ID。报告列出匹配的符号名、定义位置，以及项目相对路径、行号和引用片段；省略 `--output` 时直接打印到终端，指定 `--output PATH` 时保存为 Markdown 文件。

以下命令使用仓库内的图书馆示例，展示建立索引、查询符号和导出 Markdown 的完整流程：

```sh
uv run atlas scan examples/reading_tours/project --out .atlas
uv run atlas search load_library --atlas .atlas --kind function
uv run atlas symbol-usage load_library --atlas .atlas
uv run atlas symbol-usage load_library --atlas .atlas --output .atlas/load-library-usage.md
```

第二条命令确认索引中的符号名称和定义位置，第三条命令在终端查看引用报告，第四条命令将同一报告保存为 Markdown。修改源码后应重新扫描或运行 `incremental-index`，再查询最新的引用位置。

运行 `python scripts/smoke_symbol_usage_report.py` 可在临时多文件项目中通过真实 CLI 验证函数和类的定义位置、跨文件导入与调用行号、Markdown 导出及无匹配提示；临时项目和索引会在脚本结束时清理。

### 查询混合 Python 与 Rust 项目

`scan` 可以把同一项目目录中的 Python 与 Rust 源码放入一个索引；之后用 `symbol-usage` 查询目标符号，会列出该符号在已索引文件中的静态可解析导入与调用位置。下面的内置示例包含两个独立的小项目：Python 的 `total_price` 与 Rust 的 `score_items` 各自在本语言文件中被导入和调用。这展示的是混合语言索引与逐符号查询，不表示 Python 和 Rust 之间存在跨语言调用关系。

从仓库根目录运行以下命令，索引和 Markdown 报告均写入临时目录：

```sh
ATLAS_REFERENCE_DIR=${ATLAS_REFERENCE_DIR:-$(mktemp -d "${TMPDIR:-/tmp}/atlas-references.XXXXXX")}
uv run atlas scan examples/symbol_references/project --out "$ATLAS_REFERENCE_DIR/index"
uv run atlas symbol-usage total_price --atlas "$ATLAS_REFERENCE_DIR/index" \
  --output "$ATLAS_REFERENCE_DIR/total-price.md"
uv run atlas symbol-usage score_items --atlas "$ATLAS_REFERENCE_DIR/index" \
  --output "$ATLAS_REFERENCE_DIR/score-items.md"
```

`total-price.md` 会列出 `python_shop/pricing.py` 中的定义，以及 `python_shop/checkout.py` 中的导入和调用；`score-items.md` 会列出 `rust_shop/src/pricing.rs` 中的定义，以及 `rust_shop/src/main.rs` 中的导入和调用。静态解析不能确认的动态或间接关系不会作为已解析引用报告；不同语言中的同名符号仍是不同定义，查询存在歧义时请使用符号限定名或 ID。

## 生成符号上下文包

`atlas symbol-context SYMBOL --atlas INDEX [--output PATH]` 以指定索引为准，将函数或类型的定义、项目相对路径、行号、直接引用位置及代码片段汇总为 Markdown。定义和普通调用片段取自索引快照；对于导入引用，命令只读访问索引收录的项目内源码文件，并仅在文件 SHA-256 与索引记录一致时提取原始导入语句，否则明确标注片段不可用。命令不会重新扫描项目或上传代码；写入报告时也不会覆盖已索引源码或索引文件。报告会单独标注索引中可识别但无法解析到确定目标的引用，并说明静态索引覆盖范围有限；未列出的代码位置不代表仓库中不存在引用。

在本仓库根目录运行以下两条命令，即可为内置示例建立索引，再将符号上下文包写入指定文件：

```sh
uv run atlas scan examples/reading_tours/project --out .atlas
uv run atlas symbol-context load_library --atlas .atlas --output .atlas/load-library-context.md
```

修改源码后，应先重新运行 `scan` 或 `incremental-index` 更新索引，再生成上下文包。

若符号名称对应多个定义，命令会列出候选及其相对路径、定义行号，不会任意选择。使用 `--path` 选择文件；同一文件中仍有多个定义时，再用 `--line` 指定定义行号。以下示例使用含两个同名函数的内置项目：

```sh
uv run atlas scan examples/callers/project --out .atlas
uv run atlas symbol-context calculate_discount --atlas .atlas
uv run atlas symbol-context calculate_discount --atlas .atlas --path sample_store/pricing.py --line 4 --output .atlas/pricing-context.md
```

可运行真实 CLI 端到端冒烟脚本，验证索引建立、Markdown 内容、同名消歧、未找到提示、排除目录和源码只读：

```sh
uv run python scripts/smoke_symbol_context_pack.py
```

## 编排源码阅读路线

`atlas tour` 可把关键类、函数或文件行范围排成有讲解的项目入门路线。步骤和说明保存在项目内的 JSON 文件中，适合版本管理；导出的 HTML 自包含，可离线打开，按顺序查看导航、源码摘录、路径和行号。若导出时发现源码位置已失效，报告会明确标出需要维护的步骤，而不会静默换成附近的代码。

仓库中的小型图书馆示例依次介绍核心类、读取函数和程序入口；在仓库根目录运行：

```sh
uv run atlas tour create examples/reading_tours/project project-entry
uv run atlas tour add examples/reading_tours/project project-entry --symbol Library --explanation '先看核心类：它保存书名，并负责按关键词筛选。'
uv run atlas tour add examples/reading_tours/project project-entry --symbol load_library --explanation '再看数据入口：它读取文本文件并构造 Library。'
uv run atlas tour add examples/reading_tours/project project-entry --file reading_app.py --start 21 --end 25 --explanation '最后从程序入口跟踪调用顺序，观察前两步如何串起来。'
uv run atlas tour list examples/reading_tours/project project-entry
uv run atlas tour export examples/reading_tours/project project-entry
```

HTML 默认写入 `examples/reading_tours/project/reading_tours/project-entry.html`。可以用 `atlas tour move` 调整步骤顺序，用 `atlas tour edit` 修改说明，用 `atlas tour remove` 删除步骤；路线示例和更多操作见[源码阅读路线示例](examples/reading_tours/README.md)。

## 查找 Python 函数的调用者

`atlas callers` 从指定函数向上追踪直接调用者和有限层数的上游调用者。它能识别同模块调用、可静态解析的项目模块导入以及导入别名调用。同名但不相关的函数不会仅凭名称混入结果。目标可通过模块限定符号指定，也可用文件和定义行号选择。`--depth` 是从目标开始的最大调用边数。终端会列出每个静态调用点的文件、行号和代码片段。所选函数内部无法确认目标的动态调用会作为未解析项单独标注，不会加入调用链。

下面的完整流程先搜索示例项目中的 `calculate_discount` 定义，再查询 `sample_store.pricing` 中该函数的调用者。示例项目还在 `sample_store.reporting` 中定义了同名函数，搜索结果里的路径和行号可用于区分两个定义。`callers --file` 使用项目相对路径和定义行号定位目标，`callers --symbol` 则使用模块限定名；两种写法都指向 `sample_store.pricing.calculate_discount`。调用关系查询会复用 `scan` 生成的索引，`--atlas` 可接收索引目录或其中的 `index.json` 文件：

```sh
export TMPDIR="${TMPDIR:-/tmp}"
export UV_PROJECT_ENVIRONMENT="$TMPDIR/venv"
export UV_CACHE_DIR="$TMPDIR/uv-cache"
CALLERS_ATLAS="$TMPDIR/callers-atlas"
uv run atlas scan examples/callers/project --out "$CALLERS_ATLAS"
uv run atlas symbol-query calculate_discount --atlas "$CALLERS_ATLAS" --kind function --calls
uv run atlas symbol-query calculate_discount --atlas "$CALLERS_ATLAS" --kind function --calls --format json
uv run atlas callers examples/callers/project --atlas "$CALLERS_ATLAS" --file sample_store/pricing.py --line 4 --depth 3
uv run atlas callers examples/callers/project --atlas "$CALLERS_ATLAS" --symbol sample_store.pricing.calculate_discount --depth 3
```

符号查询的文本结果会显示每项定义的限定名、相对路径、定义行号和直接调用位置；JSON 结果还会在 `data.results` 中提供 `qualname`、`path`、`line` 和 `calls` 字段。按文件与行号查询调用者时，`--line` 指定义所在行，不是调用点所在行。上面的 `callers` 查询会列出该定义的直接调用者 `build_invoice`，以及更上游的 `submit_order` 和 `checkout_route`。

也可以将调用点报告保存为离线 HTML，或用另一个同名定义的位置进行查询：

```sh
uv run atlas callers examples/callers/project --atlas "$CALLERS_ATLAS/index.json" --file sample_store/pricing.py --line 4 --depth 3 --html "$TMPDIR/callers.html"
uv run atlas callers examples/callers/project --atlas "$CALLERS_ATLAS" --file sample_store/reporting.py --line 4 --depth 3
uv run atlas callers examples/callers/project --atlas "$CALLERS_ATLAS" --symbol sample_store.callbacks.invoke
```

查询 `sample_store.callbacks.invoke` 时，终端会提示“未发现可静态解析的调用者。”，并将函数内部的 `callback(subtotal)` 标为动态调用。打开 `$TMPDIR/callers.html` 后，点击调用位置可在报告侧栏查看对应的调用语句和精确文件行号，并可从侧栏链接打开本机源码文件。示例覆盖跨文件导入别名、同名函数和动态回调。安装后的 CLI 冒烟脚本位于 `examples/callers/smoke.py`：

```sh
python examples/callers/smoke.py
```

### 只查找直接调用者

如果只关心目标函数的直接调用点，可使用 `atlas direct-callers`。它要求用 `--symbol` 以“模块名.顶层函数名”的格式指定唯一目标，只展开一层调用者；`--atlas` 可选，既可传索引目录，也可传其中的 `index.json`，不指定时会直接扫描项目。该命令不提供按文件/行号选目标、调整深度或生成 HTML 的选项。它复用 `callers` 的静态解析能力，能识别同模块调用、可解析的项目内导入及导入别名；动态属性调用、星号导入等形式可能无法识别，因此零结果不代表运行时一定无人调用。

```sh
uv run atlas direct-callers examples/direct_callers/project --symbol direct_caller_demo.pricing.target
```

已激活 pip 或 uv 创建的虚拟环境时，也可以直接运行 `atlas`。

```sh
atlas direct-callers examples/direct_callers/project \
  --symbol direct_caller_demo.pricing.target
```

需要复用已经生成的索引时，可以显式传入索引目录或其中的 `index.json`。

```sh
ATLAS_DEMO_DIR=${ATLAS_DEMO_DIR:-$(mktemp -d "${TMPDIR:-/tmp}/atlas-demo.XXXXXX")}
atlas scan examples/direct_callers/project --out "$ATLAS_DEMO_DIR/direct-callers-index"
atlas direct-callers examples/direct_callers/project \
  --atlas "$ATLAS_DEMO_DIR/direct-callers-index" \
  --symbol direct_caller_demo.pricing.target
```

上面的查询只列出 `imported_alias_caller`、`module_alias_caller` 和 `same_module_caller`，不会继续展开更上游的调用者。文本结果包含目标定义位置、固定的展开深度 `1`、调用者定义位置，以及调用语句所在行和代码片段：

```text
函数调用者：direct_caller_demo.pricing.target
目标位置：direct_caller_demo/pricing.py:4
展开深度：1（直接调用者为第 1 层）

第 1 层：direct_caller_demo.alias_callers.imported_alias_caller（direct_caller_demo/alias_callers.py:7）
  调用位置：direct_caller_demo/alias_callers.py:8
  调用语句：renamed_target(value)

第 1 层：direct_caller_demo.alias_callers.module_alias_caller（direct_caller_demo/alias_callers.py:11）
  调用位置：direct_caller_demo/alias_callers.py:12
  调用语句：pricing_module.target(value)

第 1 层：direct_caller_demo.pricing.same_module_caller（direct_caller_demo/pricing.py:10）
  调用位置：direct_caller_demo/pricing.py:11
  调用语句：target(value)

所选函数内部的动态或未解析调用（不作为调用者计入调用链）：
direct_caller_demo.pricing.target → callback（direct_caller_demo/pricing.py:6）：动态调用或外部调用，无法静态解析
  调用语句：callback(value)
静态分析边界：仅确认可解析的直接调用；动态属性调用、星号导入等形式可能无法识别。零结果不代表无人调用。
```

## 查看直接调用关系

`symbol-calls PROJECT` 会直接扫描指定的 Python 项目，不依赖 `scan` 生成的已有索引。使用 `--symbol` 按函数名、限定名或符号 ID 查询，或使用 `--file` 与 `--line` 按定义所在位置查询；两种方式须选其一。该命令会列出目标函数的直接调用者和它直接调用的函数。查询范围包括同一文件中的函数，以及通过明确导入关系可确认的项目内函数；报告展示调用文件和行号，并提供可展开的两层调用关系。点击调用边可查看实际调用语句，点击函数节点可跳回源码。

```sh
uv run atlas symbol-calls examples/symbol_calls/project --symbol sample_app.billing.calculate_total
uv run atlas symbol-calls examples/symbol_calls/project --symbol sample_app.billing.calculate_total --format html --out /tmp/calculate-total-calls.html
```

查询文件位置时使用 `--file` 和 `--line` 指定目标定义所在行，也可用 `--direction incoming|outgoing|both` 选择调用方向，或用 `--format text|json|html` 选择输出格式。动态调用、复杂方法派发以及存在歧义的同名函数会标记为未解析，不会猜测目标。递归调用会作为边显示，展开报告不会无限递归。示例项目与真实 CLI 冒烟脚本位于 `examples/symbol_calls/`：

```sh
uv run python examples/symbol_calls/smoke.py
```

## 从已有索引生成符号影响报告

`symbol-impact` 使用 `scan` 已生成的 Atlas 索引查询符号，不会为这次查询重新扫描源码。报告将调用者（`caller`）、被调用者（`callee`）和未解析调用分开列出，并为关系记录提供项目内文件路径、行号和关系类型。可用 `--depth` 限制调用关系展开层数，并用 `--markdown` 将报告写入 Markdown 文件：

```sh
SYMBOL_ATLAS="${TMPDIR:-/tmp}/symbol-calls-atlas"
uv run atlas scan examples/symbol_calls/project --out "$SYMBOL_ATLAS"
uv run atlas symbol-impact examples/symbol_calls/project --atlas "$SYMBOL_ATLAS" --symbol sample_app.billing.calculate_total --depth 2 --markdown "${TMPDIR:-/tmp}/symbol-impact.md"
```

运行 `uv run python scripts/smoke_symbol_impact_report.py` 可在临时示例项目中通过真实 CLI 复验调用位置，并检查终端和 Markdown 报告；脚本会确认 Markdown 中的调用者及其文件行号。

查询名称没有匹配项时，命令会提示未找到符号；同名符号对应多个定义时会列出候选位置，并提示改用限定名或符号 ID。

## 审阅无调用者函数候选

`dead-code-candidates` 会利用 Python 代码索引和静态调用关系，列出当前未发现可解析的项目内直接调用者的函数，并在报告中提供文件路径、行号和符号名称。HTML 清单可浏览并跳转到源码，CSV 文件可用于筛选和维护者规划清理工作。`__all__` 中声明的导出函数、导出类及其方法和已识别的路由处理函数会附带审阅标记；扫描范围目前限于 Python 函数。

```sh
uv run atlas dead-code-candidates examples/dead_code_candidates/project --html /tmp/dead-code-candidates.html --csv /tmp/dead-code-candidates.csv
```

省略 `--html` 或 `--csv` 时，对应文件会写入项目目录下的 `.atlas/dead-code-candidates.html` 或 `.atlas/dead-code-candidates.csv`。CSV 包含符号名、相对路径、定义行号、扫描状态、审阅标记和限定名。

“未发现调用者”只是静态扫描结果，不代表函数确定可以删除。动态调用、反射、插件机制、外部消费者和公开入口可能不会形成可解析的项目内调用边；请逐条查看源码并确认函数用途后再决定是否清理。

仓库附带的原创示例覆盖有调用者的普通函数、历史遗留候选和 `__all__` 公开扩展入口。安装开发版本后运行冒烟脚本，会调用真实 CLI 并核对候选、源码行号、HTML 跳转及 CSV 导出：

```sh
python examples/dead_code_candidates/smoke.py
```

## 生成仓库导览

`atlas repository-tour PROJECT` 扫描项目目录，汇总可索引模块、静态解析的模块间依赖，以及识别到的常见项目入口点。默认将 Markdown 报告输出到终端；通过 `--format json` 可输出 JSON，通过 `--output PATH` 可将所选格式保存到文件。

使用仓库内的依赖图示例生成导览：

```sh
uv run atlas repository-tour examples/dependency_map/project
uv run atlas repository-tour examples/dependency_map/project --format json --output /tmp/repository-tour.json
```

Markdown 和 JSON 报告都包含模块路径、依赖关系和入口点信息；没有发现模块或常见入口时，Markdown 会注明相应情况。

## 生成项目模块导览

`atlas module-guide PROJECT` 按目录整理项目模块，并为每个模块汇总用途、主要文件和入口位置。默认以 Markdown 输出到终端；使用 `--output PATH` 可将报告保存到文件，`--format json` 可切换为 JSON 格式。

为示例项目生成 Markdown 导览，或导出便于脚本处理的 JSON：

```sh
uv run atlas module-guide examples/sample-project --output /tmp/module-guide.md
uv run atlas module-guide examples/sample-project --format json --output /tmp/module-guide.json
```

## 浏览架构图

`scan` 会依据已解析的导入和静态跨模块调用，生成按包聚类的依赖图。在浏览器中选择一个包可展开其子包，再选择模块即可高亮依赖并查看索引到的符号源码。架构图同时导出为 Mermaid、SVG 和独立 HTML 文件。

用内置的商店示例试跑扫描和图表生成：

```sh
uv run atlas scan examples/architecture_demo --out /tmp/atlas-architecture-demo
uv run atlas diagram /tmp/atlas-architecture-demo --format html
```

打开 `/tmp/atlas-architecture-demo/architecture.html`，点击 `atlas_shop.api`，再在源码查看器中选择 `checkout`，即可查看 `api.py:4` 的源码。同一索引还包含 `architecture.svg` 和 `architecture.mmd`。也可以按包筛选，或从已有索引单独导出图表：

```sh
uv run atlas diagram /tmp/atlas-architecture-demo --package atlas_shop.domain --format svg --out /tmp/domain.svg
uv run atlas diagram /tmp/atlas-architecture-demo --format mermaid --out /tmp/architecture.mmd
```

## 导出可编辑的目录关系图

`atlas architecture-diagram` 从 `scan` 生成的索引目录或 `index.json` 读取模块依赖，并按目录层级汇总为 Mermaid 图。`--depth` 默认值为 `1`，表示按项目根目录下的第一层目录汇总；增大深度即可查看更细的目录关系。根目录中的模块归入“项目根目录”节点。箭头从引用方指向依赖项，循环依赖的节点和连线会以红色标出，边标签也会注明循环依赖及引用数量。

`--directory` 按项目相对目录筛选图表范围，默认值为 `.`，即整个项目；例如 `--directory backend` 只显示 `backend/` 中的模块及其内部依赖。`--depth` 控制目录节点保留的路径层级和汇总粒度，不会筛掉其他目录。两者可组合使用，先筛选目录，再决定范围内的目录汇总层级。

扫描内置示例并导出第一层目录关系图：

```sh
uv run atlas scan examples/architecture_diagram/project --out .tmp/architecture-diagram-index
uv run atlas architecture-diagram .tmp/architecture-diagram-index --depth 1 --out .tmp/architecture.mmd
```

将 `.tmp/architecture.mmd` 粘贴到支持 Mermaid 的文档中即可继续编辑和分享。指定 `backend` 可只查看后端目录；将深度调为 `2` 后，图中会展开 `backend/internal`：

```sh
uv run atlas architecture-diagram .tmp/architecture-diagram-index/index.json --directory backend --depth 2 --out .tmp/architecture-detailed.mmd
```

省略 `--out` 时，图表会写入索引目录下的 `architecture-diagram.mmd`。真实示例项目的 CLI 烟测已通过，扫描结果包含 6 个模块和 3 个符号；全项目深度为 `2` 的图展开 `backend/internal`，并将 `backend` 与 `frontend` 之间的双向循环依赖标红，导出的 Mermaid 文件通过 Mermaid 12.4.1 解析器校验。过滤到 `backend` 的图则只保留该范围内的依赖。

## 生成项目技术栈概览

`atlas architecture-report` 会扫描目标项目并生成独立 HTML 页面，汇总主要语言、框架、入口文件和关键依赖。文件路径可点击打开对应源码，方便快速定位项目代码。

为仓库内的原创示例项目生成概览：

```sh
uv run atlas architecture-report examples/architecture_report/project --html /tmp/architecture-report.html
```

省略 `--html` 时，报告默认写入目标项目的 `.atlas/architecture-report.html`。生成的页面可直接在浏览器中打开。示例项目位于 `examples/architecture_report/`。

## 生成模块概览

`atlas module-overview [--atlas INDEX] [--output PATH]` 复用已有索引生成模块概览，无需重新扫描项目。默认读取当前目录下的 `.atlas` 索引，在终端显示各模块的文件数和 Python、Rust 语言分布。指定 `--atlas INDEX` 可读取其他索引目录或 `index.json` 文件；指定 `--output PATH` 可将概览导出为 Markdown 文件。

统计范围以已有索引为准，当前扫描器支持 Python、Rust，不代表目录内所有文件。模块按索引中的 `package` 字段聚合，未提供时按模块名称的顶层包聚合；未显式记录 `language` 的 Python 文件仍计入 Python 统计。

如果索引尚不存在，先运行 `atlas scan PROJECT --out INDEX`，再通过 `--atlas INDEX` 读取同一索引。例如，在仓库根目录运行以下命令：

```sh
uv run atlas scan examples/dependency_map/project --out .atlas
uv run atlas module-overview
uv run atlas module-overview --atlas .atlas --output reports/module-overview.md
```

## 生成可分享的模块依赖图

`atlas dependency-map PROJECT [--format html|mermaid] [--out PATH | --html PATH]` 直接扫描 Python 或 Rust 项目，复用 Atlas 的代码索引与模块依赖分析，生成 Mermaid 或独立 HTML 图表。

箭头从引用方指向被依赖模块，同一模块对的导入和调用关系会合并，依赖数量按不同模块统计。Mermaid 节点显示完整模块名、直接依赖数和被依赖数，便于定位依赖较多的模块，以及被多个模块共同使用的模块。图中只包含可静态解析的项目内关系。

先按[安装与快速开始](#安装与快速开始)完成安装，并在仓库根目录运行以下命令，分别导出 Mermaid 和可离线打开的 HTML：

```sh
uv run atlas dependency-map examples/module_graph/sample_project --format mermaid --out /tmp/module-graph.mmd
uv run atlas dependency-map examples/module_graph/sample_project --html /tmp/module-graph.html
```

HTML 页面可交互地按软件包、目录或语言筛选；这些是页面筛选项，不是 `dependency-map` 的命令行参数。Mermaid 是静态导出，不提供交互筛选。示例中的 `parse_failure.py` 故意包含语法错误；命令会把解析诊断写到标准错误并继续生成图，但不会在图中附带失败文件清单，因此请将结果视为不完整分析，而不要把缺失关系当成“无依赖”。

从仓库根目录运行以下命令，在终端查看 Mermaid 图，或将图保存为文件。

```sh
uv run atlas dependency-map examples/dependency_map/project --format mermaid
uv run atlas dependency-map examples/dependency_map/project --format mermaid --out /tmp/dependency-map.mmd
```

Mermaid 格式省略 `--out` 时，标准输出只包含图表，可直接重定向到文件。生成的 `.mmd` 文件可粘贴到支持 Mermaid 的 Markdown 文档或编辑器中继续编辑和分享。

内置示例的实际输出包含 7 个模块和 6 条依赖边。`sample_store.app` 与 `sample_store.checkout` 各直接依赖 2 个模块，`sample_store.catalog` 被 2 个模块直接依赖。

```mermaid
flowchart LR
  subgraph c0["sample_store"]
    n0["sample_store · 直接依赖 0 · 被依赖 0 · 无已解析的项目内直接依赖"]
    n1["sample_store.__main__ · 直接依赖 1 · 被依赖 0"]
    n2["sample_store.app · 直接依赖 2 · 被依赖 1"]
    n3["sample_store.catalog · 直接依赖 1 · 被依赖 2"]
    n4["sample_store.checkout · 直接依赖 2 · 被依赖 1"]
    n5["sample_store.inventory · 直接依赖 0 · 被依赖 1 · 无已解析的项目内直接依赖"]
    n6["sample_store.pricing · 直接依赖 0 · 被依赖 1 · 无已解析的项目内直接依赖"]
  end
  n1 --> n2
  n2 --> n3
  n2 --> n4
  n3 --> n5
  n4 --> n3
  n4 --> n6
```

Mermaid 图中，模块没有已解析的项目内直接依赖时，节点会注明“无已解析的项目内直接依赖”，并继续显示已有的被依赖关系。未识别到可分析的 Python 或 Rust 模块时，图中会显示“未识别到可分析的 Python 或 Rust 模块”。外部依赖、动态导入和无法静态确认的关系可能缺失。

省略 `--format` 时默认生成 HTML。可用 `--out PATH` 或 `--html PATH` 指定 HTML 路径，两种路径参数互斥。Mermaid 文件路径使用 `--out`。生成可离线打开的 HTML 图表可运行以下命令。

```sh
uv run atlas dependency-map examples/dependency_map/project --html /tmp/dependency-map.html
```

HTML 省略输出路径时，默认写入项目的 `.atlas/dependency-map.html`。生成后可在文件管理器中双击 HTML，或在浏览器中打开该文件。页面支持离线浏览，可按软件包、目录或语言筛选，点击模块节点查看模块名称、直接依赖、直接依赖者、源码、符号和关系。源码链接包含文件路径与行号。示例项目见 [`examples/dependency_map/`](examples/dependency_map/README.md)。

以下冒烟脚本在临时目录创建真实 Git 仓库，通过 CLI 核对 Mermaid 模块与依赖边、依赖数量、无依赖及无可识别模块提示、未知模块候选和 HTML 默认导出。原有 HTML 冒烟脚本可继续核对网页节点、依赖边和源码链接。

```sh
python scripts/smoke_module_dependency_map.py
python scripts/smoke_dependency_graph.py
```

`module-deps` 的文本输出、Mermaid 直接依赖边和无效模块提示可另用以下冒烟脚本检查：

```sh
python scripts/smoke_module_dependency_graph.py
```

## 查询单个文件的依赖关系

`atlas file-deps PROJECT FILE` 查询一个 Python 或 Rust 源文件的直接依赖关系。结果分为“直接依赖”和“被依赖”两节，分别列出该文件静态导入的项目内文件，以及项目内直接导入该文件的文件；每条关系附模块标识、相对路径、语言和导入行号，不展开传递依赖。`FILE` 使用相对于 `PROJECT` 的源码路径，因此同名文件也能通过完整路径区分。

从仓库根目录运行以下命令，可查询 Python 和 Rust 示例中的跨目录引用、同名 `catalog` 文件，以及独立文件：

```sh
uv run atlas file-deps examples/file_dependencies/project python_shop/orders/checkout.py
uv run atlas file-deps examples/file_dependencies/project python_shop/products/catalog.py
uv run atlas file-deps examples/file_dependencies/project python_shop/reports/catalog.py
uv run atlas file-deps examples/file_dependencies/project rust_shop/src/orders/checkout.rs
uv run atlas file-deps examples/file_dependencies/project python_shop/standalone.py
```

结果只覆盖静态解析可确认的项目内直接导入，不代表运行时影响分析。外部包、动态导入和 Rust 宏展开不在分析范围内；静态解析无法确认的关系可能缺失。若索引中的模块标识重复，查询会拒绝有歧义的目标文件，或省略无法可靠归属的关系，避免把同名文件误报为依赖。示例项目见 [`examples/file_dependencies/`](examples/file_dependencies/README.md)。

例如，查询 `python_shop/products/catalog.py` 会显示它依赖的货币格式化文件，以及直接导入它的结账文件：

```text
文件：python_shop/products/catalog.py（语言：python）
直接依赖（1）：
  python_shop.shared.currency（python_shop/shared/currency.py；语言：python；行号：1）
被依赖（1）：
  python_shop.orders.checkout（python_shop/orders/checkout.py；语言：python；行号：1）

提示：无法静态解析的导入不会列出；外部包、动态导入和 Rust 宏展开不在分析范围内。
```

## 导出聚焦模块的局部 Mermaid 图

当完整的模块依赖图过大，只想围绕一个模块查看附近关系时，可以先用 `scan` 建立索引，再用 `focused-map` 从该索引导出局部 Mermaid 图和路径清单。该命令不重新扫描源码，也不会重建 Git 影响或依赖路径报告。

```text
atlas focused-map --atlas INDEX --module 模块 [--direction dependencies|dependents] [--depth 层数] [--out MARKDOWN]
```

### 可复现的小项目

下面的示例只在 `TMPDIR` 中创建项目和输出文件。先按[安装与快速开始](#安装与快速开始)完成安装，并在仓库根目录、已激活的虚拟环境中运行：

```sh
FOCUSED_DEMO_DIR=$(mktemp -d "${TMPDIR:-/tmp}/atlas-focused-mermaid.XXXXXX")
PROJECT="$FOCUSED_DEMO_DIR/project"
INDEX="$FOCUSED_DEMO_DIR/index"
mkdir -p "$PROJECT/mini_store"
cat > "$PROJECT/mini_store/__init__.py" <<'PY'
PY
cat > "$PROJECT/mini_store/entry.py" <<'PY'
from .service import checkout
PY
cat > "$PROJECT/mini_store/service.py" <<'PY'
from .catalog import get_product

def checkout(product_id: str) -> bool:
    return get_product(product_id)
PY
cat > "$PROJECT/mini_store/catalog.py" <<'PY'
from .inventory import is_available

def get_product(product_id: str) -> bool:
    return is_available(product_id)
PY
cat > "$PROJECT/mini_store/inventory.py" <<'PY'
def is_available(product_id: str) -> bool:
    return bool(product_id)
PY
cat > "$PROJECT/mini_store/audit.py" <<'PY'
from .service import checkout
PY

# 正式扫描命令：先把项目源码建立为 Atlas 索引。
atlas scan "$PROJECT" --out "$INDEX"
```

中心模块建议使用精确的项目相对路径 `mini_store/service.py`，而不是只写 `service` 或含糊的短名称；当仓库中存在同名模块时，路径可以明确选中目标文件。也可以使用索引中的完整 module id（本例为 `mini_store.service`）。扫描完成后，分别导出中心模块的直接依赖和直接依赖方：

```sh
atlas focused-map --atlas "$INDEX" \
  --module "mini_store/service.py" \
  --direction dependencies --depth 1 \
  --out "$FOCUSED_DEMO_DIR/service-dependencies.md"

atlas focused-map --atlas "$INDEX" \
  --module "mini_store/service.py" \
  --direction dependents --depth 1 \
  --out "$FOCUSED_DEMO_DIR/service-dependents.md"
```

`dependencies` 沿“中心模块依赖的模块”展开，箭头仍表示“依赖方 → 被依赖方”；本例会看到 `mini_store.service → mini_store.catalog`。`dependents` 沿反方向查找“依赖中心模块的模块”，但输出中的箭头仍保持源码依赖方向；本例会看到 `mini_store.entry → mini_store.service` 和 `mini_store.audit → mini_store.service`。`--depth 0` 只保留中心模块，`--depth 1` 包含直接关系，`--depth 2` 继续包含两跳范围；它表示静态模块依赖的层数，不是函数调用深度或运行时执行次数。

### 内嵌 Mermaid 和路径清单

例如，以 `mini_store/service.py` 为中心继续展开两层：

```sh
atlas focused-map --atlas "$INDEX" \
  --module "mini_store/service.py" \
  --direction dependencies --depth 2 \
  --out "$FOCUSED_DEMO_DIR/service-dependencies-depth2.md"
```

导出的 Markdown 中，Mermaid 图如下（节点编号在同一索引的不同聚焦范围间保持稳定）：

```mermaid
flowchart LR
  subgraph c0["mini_store"]
    n2["mini_store.catalog"]
    n4["mini_store.inventory"]
    n5["mini_store.service"]
  end
  n2 --> n4
  n5 --> n2
```

模块表和路径清单同时给出相对于 `$PROJECT` 的源码位置，以及按所选方向计算的最短模块距离：

```markdown
## 模块与源码路径

| 模块 | 源码位置 | 距中心层数 |
| --- | --- | --- |
| `mini_store.catalog` | `mini_store/catalog.py:1` | 1 |
| `mini_store.inventory` | `mini_store/inventory.py:1` | 2 |
| `mini_store.service` | `mini_store/service.py:1` | 0 |

## 路径清单

每个可达模块展示一条最短静态路径；箭头仍表示原始依赖方向。

- `mini_store/service.py:1` → `mini_store/catalog.py:1`
- `mini_store/service.py:1` → `mini_store/catalog.py:1` → `mini_store/inventory.py:1`
```

切换为 `dependents --depth 1` 时，局部图会保留源码方向：

```mermaid
flowchart LR
  subgraph c0["mini_store"]
    n1["mini_store.audit"]
    n3["mini_store.entry"]
    n5["mini_store.service"]
  end
  n1 --> n5
  n3 --> n5
```

```markdown
## 路径清单

每个可达模块展示一条最短静态路径；箭头仍表示原始依赖方向。

- `mini_store/audit.py:1` → `mini_store/service.py:1`
- `mini_store/entry.py:1` → `mini_store/service.py:1`
```

图中包含所选模块之间的全部静态关系，包括环和跨分支关系；路径清单则为每个可达模块展示一条最短路径，并不枚举所有可能路径。这些边是扫描器能够解析出的**静态模块依赖**，不是运行时调用追踪：函数是否真正执行、动态导入、反射、插件注册或方法派发，都不会因为出现在图中而得到确认。外部依赖和无法静态解析的关系也不会自动加入图中。源码变更后，需先重新扫描以更新索引。

命令成功后，Markdown 文件同时包含 Mermaid 代码块和模块路径清单；省略 `--out` 可直接输出到终端。完成安装后还可以运行仓库自带冒烟脚本，在临时项目中通过正式 CLI 复验路径、方向、深度、同名模块路径选择和 Mermaid 输出：

```sh
python3 scripts/smoke_focused_mermaid_map.py
```

## 查询单个模块的依赖

`atlas module-deps <project> <module> [--format text|mermaid] [--out PATH]` 查询指定模块的直接依赖。`<project>` 是项目源码根目录；`<module>` 可使用索引 module id（例如 `sample_store.checkout`）或精确的项目相对源码路径。命令优先匹配 module id；路径会统一斜杠并忽略开头的 `./`。`--format` 默认是 `text`；省略 `--out` 时结果输出到终端，指定 `--out` 可将结果写入文件。Mermaid 格式既可直接输出到终端，也可保存为 `.mmd` 文件。

使用仓库附带的商店项目查询 `sample_store.checkout`，或将 Mermaid 图保存到文件：

```sh
uv run atlas module-deps examples/dependency_map/project sample_store.checkout
uv run atlas module-deps examples/dependency_map/project sample_store.checkout --format mermaid
uv run atlas module-deps examples/dependency_map/project sample_store.checkout --format mermaid --out /tmp/checkout-deps.mmd
```

结果只包含已解析的项目内直接依赖；没有匹配到依赖时会明确显示空结果。箭头从指定模块指向其依赖模块。若提示找不到模块，请检查命令输出中的候选 module id 和源码路径，并确认 `<project>` 指向包含目标源码的项目根目录。

## 查询依赖某个模块的直接影响范围

`atlas module-impact <project> <module> [--format markdown] [--out PATH]` 查询项目中直接依赖指定模块的模块，并列出可定位到的关系源码位置。`<project>` 是项目源码根目录；`<module>` 可使用 module id（例如 `sample_store.catalog`）或精确的项目相对源码路径（例如 `sample_store/catalog.py`）。默认结果输出到终端；使用 `--format markdown` 可生成 Markdown，配合 `--out` 可写入文件：

```sh
uv run atlas module-impact examples/dependency_map/project sample_store.catalog
uv run atlas module-impact examples/dependency_map/project sample_store/catalog.py --format markdown --out /tmp/catalog-impact.md
```

查询 `sample_store.catalog` 的结果示意如下；每个依赖者下列出可定位的 `路径:行号`：

```text
模块：sample_store.catalog（sample_store/catalog.py）
直接依赖者（2）：
  sample_store.app（sample_store/app.py）
    sample_store/app.py:1, sample_store/app.py:6
  sample_store.checkout（sample_store/checkout.py）
    sample_store/checkout.py:1, sample_store/checkout.py:6
```

若模块不存在、路径无法匹配或项目没有已索引模块，命令会报告未找到模块并提供可用候选；若模块存在但没有直接依赖者，则返回正常的空结果。结果仅覆盖项目内可静态解析的直接导入和调用关系，不展开多层传递影响；外部依赖、未解析引用以及反射、动态导入或运行时派发等关系可能缺失。

## 查询模块之间的依赖路径

`module-route` 从源码中的**导入方**沿着依赖方向查找目标模块，返回一条最短的静态导入路径，并标明直接依赖、间接依赖或无路径及总跳数。边的方向是“导入模块 → 被导入模块”，不是反向的“谁依赖了我”。该命令会直接分析项目源码，不依赖 `scan` 生成的索引；下面仍先运行 `scan`，演示陌生仓库常用的安装、扫描和查询流程。

先按[安装与快速开始](#安装与快速开始)安装 Atlas，并激活安装时创建的虚拟环境。接着从仓库外运行以下完整示例：

以下示例会在 `TMPDIR` 中创建一个包含三个业务模块的临时 Python 项目。`shop.app` 导入 `shop.service`，而 `shop.service` 再导入 `shop.catalog`，所以从 `shop.app` 到 `shop.catalog` 的路径为 `shop.app → shop.service → shop.catalog`：

```sh
ATLAS_DEMO_DIR=$(mktemp -d "${TMPDIR:-/tmp}/atlas-module-route.XXXXXX")
PROJECT="$ATLAS_DEMO_DIR/project"
INDEX="$ATLAS_DEMO_DIR/index"
mkdir -p "$PROJECT/shop"
cat > "$PROJECT/shop/__init__.py" <<'PY'
PY
cat > "$PROJECT/shop/app.py" <<'PY'
from .service import get_price
PY
cat > "$PROJECT/shop/service.py" <<'PY'
from .catalog import PRICE

def get_price():
    return PRICE
PY
cat > "$PROJECT/shop/catalog.py" <<'PY'
PRICE = 12
PY

cd "$ATLAS_DEMO_DIR"
atlas scan "$PROJECT" --out "$INDEX"
atlas module-route "$PROJECT" shop.app shop.catalog
atlas module-route "$PROJECT" shop.app shop.catalog --format json
```

第一条查询会显示 `shop.app → shop.service → shop.catalog`，关系类型为“间接依赖”，总跳数为 `2`；若从 `shop.app` 查询到直接导入的模块，则标记为“直接依赖”，只有一跳。反向查询不会自动倒转边：只有从起点沿实际导入方向可达目标时才有路径。路径中的模块及导入位置均使用仓库相对路径，不会显示临时项目的绝对目录。

在仓库根目录运行以下命令，可通过隔离安装的正式 CLI 复验中文帮助、扫描索引中的真实有向边、直接依赖、间接最短路径、反向不可达和循环依赖。记录保存在 `TMPDIR`，未设置时使用系统默认临时目录：

```sh
uv run python scripts/smoke_module_dependency_path.py
```

常用命令形式如下：

```text
atlas module-route <项目目录> <起始模块> <目标模块> [--format text|json] [--out PATH]
```

起始模块和目标模块可使用模块 ID（例如 `shop.app`），或项目根目录下精确的相对 `.py` 路径（例如 `shop/app.py`）。默认以文本输出到终端；`--format json` 输出 JSON，`--out PATH` 可将所选格式写入文件。文本结果会列出路径上的导入语句及其文件行号。

查询范围仅包括项目内可静态解析的 Python 导入；不会覆盖 Rust、外部依赖、动态导入、反射或其他运行时关系，也不会把函数调用关系当作模块依赖。这里展示的是静态依赖关系，不是程序运行时调用链。若起始模块无法到达目标模块，会明确显示无路径并附诊断信息；模块选择器无效时会报错并提供候选模块。

## 查询模块的实际闭合循环

`module-cycles` 分析项目中的 Python 和 Rust 静态模块依赖，只报告**经过所选模块并最终回到该模块**的闭合循环。依赖边按解析方向展示：导入方 → 被导入模块，或调用方所在模块 → 被调用符号所在模块。仅从所选模块出发但没有回到它的依赖链，不算循环；与所选模块无关的其他循环也不会混入结果。报告为循环中的静态依赖边提供解析器找到的源码位置；若某条边无法关联到位置，会明确注明位置不可用，不会推测行号。

下面用 shell 命令在系统临时目录创建一个小型 Python 项目：`app.alpha → app.beta → app.gamma → app.alpha` 是经过 `app.alpha` 的闭合循环；`app.alpha → app.branch → app.leaf` 只是未闭合依赖链；`app.side_x ↔ app.side_y` 虽然闭合，但不经过 `app.alpha`，因此两者都不会出现在该查询的循环结果中。

```sh
ATLAS_DEMO_DIR=$(mktemp -d "${TMPDIR:-/tmp}/atlas-module-cycles.XXXXXX")
PROJECT="$ATLAS_DEMO_DIR/project"
mkdir -p "$PROJECT/app"
cat > "$PROJECT/app/__init__.py" <<'PY'
PY
cat > "$PROJECT/app/alpha.py" <<'PY'
from . import beta
from . import branch
PY
cat > "$PROJECT/app/beta.py" <<'PY'
from . import gamma
PY
cat > "$PROJECT/app/gamma.py" <<'PY'
from . import alpha
PY
cat > "$PROJECT/app/branch.py" <<'PY'
from . import leaf
PY
cat > "$PROJECT/app/leaf.py" <<'PY'
PY
cat > "$PROJECT/app/side_x.py" <<'PY'
from . import side_y
PY
cat > "$PROJECT/app/side_y.py" <<'PY'
from . import side_x
PY

atlas module-cycles "$PROJECT" app.alpha
atlas module-cycles "$PROJECT" app.alpha --limit 20 --format markdown --out "$ATLAS_DEMO_DIR/cycles.md"
cat "$ATLAS_DEMO_DIR/cycles.md"
```

命令形式为：

```text
atlas module-cycles <project> <module> [--limit N] [--format text|markdown] [--out PATH]
```

`<module>` 支持精确模块 ID 或项目相对路径，例如 `app.alpha` 或 `app/alpha.py`。默认以文本形式输出，`--limit N` 要求 `N` 为正整数，默认最多列出 `10` 个循环；符合条件的结果超过上限时，只显示最多 `N` 个，并在报告中说明结果已截断。`--format markdown` 生成 Markdown，`--out PATH` 将所选格式写入指定文件，并在终端提示写入位置。分析过程直接读取项目源码并在内存中构建索引，不要求先运行 `scan`，也不改写源码或创建、更新磁盘上的 Atlas 索引；只有显式指定 `--out` 才会写报告，且输出路径必须位于被分析项目目录之外，命令会拒绝向项目内导出。

分析仅覆盖解析器能够从项目内 Python 和 Rust 源码中静态确认的导入与符号调用关系，不执行项目代码，也不等同于运行时追踪。动态导入、反射、宏展开或条件构建等无法由当前静态解析确定的关系，以及项目外部依赖，可能缺失；因此没有报告循环不代表运行时绝对不存在循环。

## 生成模块变更风险热力图

`atlas module-risk-heatmap PROJECT [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--format text|markdown] [--out PATH]` 按模块汇总依赖关系复杂度和近期 Git 提交频率，并综合排序。排在前面的模块表示更值得优先检查的候选，不等同于缺陷概率或质量评级。`PROJECT` 是本地 Git 项目目录；`--since` 和 `--until` 可限定提交统计的日期范围；默认输出为终端文本，指定 `--format markdown` 可生成 Markdown，配合 `--out PATH` 保存报告。

在本仓库查看 2026 年的模块风险排序，或将结果导出为 Markdown：

```sh
uv run atlas module-risk-heatmap . --since 2026-01-01 --until 2027-01-01
uv run atlas module-risk-heatmap . --format markdown --out /tmp/module-risk-heatmap.md
```

若提示没有可用的 Git 历史，请确认 `PROJECT` 指向正确的本地仓库，并检查该仓库是否包含提交记录；没有提交历史时无法反映近期提交频率。

需要 JSON 数据时，可使用 `atlas graph` 扫描并同时导出 JSON 和 HTML。图中箭头从模块指向其依赖项，节点显示模块名、源码位置和关系数量；同一模块对的多次导入或调用会合并到一条边。

```sh
uv run atlas graph --root /path/to/repo
```

`graph` 默认生成项目 `.atlas/` 下的 `module-graph.json` 和 `module-graph.html`，也可用 `--json` 与 `--html` 指定输出路径。关系数量按当前可见的入边和出边计算；目录、软件包或语言筛选后会随筛选结果更新。

用仓库提供的 Python 商店示例和 Rust 示例生成图谱：

```sh
uv run atlas graph --root examples/architecture_demo --json /tmp/atlas-graphs/python.json --html /tmp/atlas-graphs/python.html
uv run atlas graph --root examples/impact_report/sample_app/rust --json /tmp/atlas-graphs/rust.json --html /tmp/atlas-graphs/rust.html
```

两个命令分别报告 6 个模块、2 条边和 2 个模块、1 条边。HTML 文件包含图谱所需的数据、样式和脚本，可以直接在浏览器离线打开，无需启动 `serve`。页面支持按软件包、目录和语言筛选，摘要与节点关系数量都会反映当前可见的节点和边。

打开 `/tmp/atlas-graphs/python.html`，将语言选为 `python`、目录选为 `atlas_shop/domain`，页面应显示 2 个模块和 0 条边，此时两个节点均显示 0 条关系。点击 `atlas_shop.domain.orders` 可在侧栏查看 `place_order` 在 `atlas_shop/domain/orders.py:4` 的源码。清除目录筛选后，该节点显示 2 条关系。打开 `/tmp/atlas-graphs/rust.html`，将语言选为 `rust`、目录选为 `src`，页面应显示 2 个模块和 1 条边。点击 `rust.discount` 可在侧栏查看 `src/discount.rs:1` 的 `apply_discount`。

侧栏支持选择模块中的符号，也提供打开本机源码文件的链接。链接包含 `#L` 行号，浏览器能否直接定位到该行取决于所用的文件查看器。

## 浏览 Git 历史

源码阅读页支持从文件路径直接进入历史：在 `serve` 页面中打开搜索结果或模块源码后，点击“查看文件历史”即可查看该文件的提交时间、作者和说明；选中提交后，右侧会显示该提交的文件清单与完整差异。这样可以从当前代码位置直接回溯文件演变。

创建一个含三次中文提交的本地 Git 仓库，然后为它建立索引并启动浏览器：

```sh
sh examples/history_view/setup_git.sh
uv run atlas scan examples/history_view/repository --out examples/history_view/repository/.atlas
uv run atlas serve examples/history_view/repository/.atlas
```

在浏览器中搜索 `price_for` 并选择它。历史面板会链接到每次提交，列出该提交中其他变更文件并显示本地差异；归属面板会标明选中源码行对应的提交。选择一条提交还可以查看它的变更文件列表和差异。

按文件路径查询最近的提交记录。结果包含提交短哈希、日期、作者、摘要、变更文件和增删行数；`--limit` 可限制提交条数：

```sh
uv run atlas history file src/catalog.py --repo examples/history_view/repository --limit 5
```

`path` 必须是仓库内的相对路径。添加 `--html /tmp/catalog-history.html` 可生成离线历史页，并展开查看该文件在每次提交中的补丁；添加 `--json` 可输出机器可读结果，其中每条记录带有 `hash`、`author`、`date`、`subject`、`files` 和 `patch` 字段。

从文件历史结果中复制目标提交哈希，可用 `--commit` 展开该文件在指定提交中的差异；参数接受提交哈希或 Git 引用：

```sh
uv run atlas history file src/catalog.py --repo examples/history_view/repository --commit HEAD~1
```

`--commit` 会显示该提交的作者、日期、摘要、文件变更信息和补丁。若要查看指定提交中的所有文件及完整差异，可使用 `atlas history commit`：

```sh
uv run atlas history commit HEAD~1 --repo examples/history_view/repository
```

也可以按函数查找相关提交，或按文件行号查看代码归属：

```sh
uv run atlas history symbol price_for --repo examples/history_view/repository --atlas examples/history_view/repository/.atlas --limit 5
uv run atlas history blame src/catalog.py --repo examples/history_view/repository --line 8
```

`history symbol`、`history commit` 和 `history blame` 也支持 `--json`。每个示例目录只需运行一次初始化脚本；如需重建历史，先删除生成的 `repository` 目录，再重新运行脚本。

## 查找近期变更热点

`atlas hotspots` 按指定的 Git 提交范围统计每个文件的变更次数，并将文件按仓库内的父目录汇总为模块热点。报告默认按变更次数从高到低排列；在 HTML 页面中也可按次数排序。点击仓库相对路径可打开报告内对应的源码位置，帮助维护者从热点清单直接定位近期改动集中的区域。

在当前仓库分析最近 20 个提交并生成报告：

```sh
uv run atlas hotspots --repo . --range HEAD~20..HEAD --html .atlas/change-hotspots.html
```

`--repo` 指定本地 Git 仓库，省略时使用当前目录；`--range` 必填，接受 Git 修订范围，例如 `main..feature` 或 `HEAD~20..HEAD`；`--html` 指定报告文件，省略时写入仓库的 `.atlas/change-hotspots.html`。执行完成后，用浏览器打开生成的 HTML，查看文件和模块统计并点击路径定位源码。

## 生成文件变更频率报告

`atlas churn` 按选定的 Git 提交范围统计文件变更频率，并导出 Markdown 报告。每个路径在单次提交中只计一次；同一路径若在多个提交中变更，则每个提交各计一次。报告包含统计范围和按变更提交次数排序的文件清单，便于识别持续改动的文件。`--repo` 默认为当前目录。

按提交范围统计最近 20 个提交，并将报告保存到 `.atlas/file-churn.md`：

```sh
uv run atlas churn --repo . --range HEAD~20..HEAD --limit 20 --output .atlas/file-churn.md
```

也可按提交日期筛选：

```sh
uv run atlas churn --repo . --since 2026-12-01 --until 2026-12-17
```

`--range` 接受 Git 修订范围；`--since` 和 `--until` 用于指定日期范围。若未指定 `--output`，报告输出到终端。

## 查看大文件与代码行数热点

`atlas large-files` 会按与代码索引相同的规则扫描 Python 和 Rust 源文件，统计文件字节数和物理源码行数（包含空行与注释），默认按文件大小降序生成可筛选的离线 HTML 报告。页面支持按路径或指标筛选，也可点击表头重新排序；文件路径链接使用相对地址，便于离线打开报告并查看源码。

默认查看文件最大的 20 个文件：

```sh
uv run atlas large-files /path/to/repository --sort size --limit 20
```

按源码行数排序，或指定报告路径：

```sh
uv run atlas large-files /path/to/repository --sort lines --limit 30
uv run atlas large-files /path/to/repository --sort size --limit 10 --html /tmp/large-files.html
```

省略 `--html` 时，报告写入项目的 `.atlas/large-files.html`。命令会显示实际输出路径；用浏览器打开 HTML，即可筛选文件并点击相对路径查看对应源码。该报告关注单个文件的规模，不重复展示 `dependency-map` 的模块依赖关系。

## 比较本地两个版本的公开接口

`atlas api-diff` 会比较本地 Git 仓库中两个提交、分支或标签的公开函数和类，列出新增、删除及签名变化，并为每项标出文件位置和对应版本的源码链接。可使用 `--format json` 输出机器可读结果；需要评审或分享时，可使用 `--format markdown --output` 导出 Markdown 文件。

```sh
uv run atlas api-diff BASE HEAD --repo /path/to/local-repository \
  --format markdown --output /tmp/api-diff.md
```

仓库附带本地两版本 API 变更评审示例，`before` 和 `after` 快照包含 Python 与 Rust API 的新增、删除和签名变化。针对你自己的本地 Git 仓库，可将两个版本替换为提交、分支或标签名：

```sh
uv run atlas api-diff before after --repo /path/to/local-repository \
  --format markdown --output /tmp/api-change-review.md
```

示例快照的结构、比较方式和预期结果见 [`examples/api_change_review/`](examples/api_change_review/README.md)。运行端到端冒烟检查，可在临时本地 Git 仓库中验证两版本公开 API 差异及 Markdown 导出：

```sh
uv run python scripts/smoke_atlas_api_change_review.py
```

## 比较两个 Git 版本的 Python 签名

`atlas signature-diff` 专门比较两个 Git 提交、分支或标签中的公开 Python 函数和方法签名；可用重复的 `--path` 将范围限定到仓库内的文件或目录。默认输出终端报告，也可用 `--format markdown` 或 `--format json`，并通过 `--output` 保存报告。

下面的示例创建两个带标签的提交，并在第二个提交后留下一个未暂存的源码签名改动：

```sh
demo_dir=$(mktemp -d "${TMPDIR:-/tmp}/atlas-signature-diff.XXXXXX")
repo="$demo_dir/repository"
sh examples/signature_changes/setup_git.sh "$repo"
git -C "$repo" status --short

uv run atlas signature-diff v1.0.0 v1.1.0 --repo "$repo" \
  --format markdown --output "$demo_dir/signature-diff.md"
uv run atlas signature-diff v1.0.0 v1.1.0 --repo "$repo" \
  --path src/signature_release/api.py --format json \
  --output "$demo_dir/signature-diff.json"
```

比较结果包含 `get_order` 和 `Order.total` 的签名变化；仅函数体变化的 `body_only` 不会列出。未暂存的 `channel` 参数不属于 `v1.0.0` 或 `v1.1.0`，不会进入报告。该静态签名报告不证明运行时兼容性，也不覆盖函数行为或调用方实际用法。完整 fixture 和预期结果见 [`examples/signature_changes/`](examples/signature_changes/README.md)。

## 生成模块接口速查页

`atlas module-reference` 会分析指定 Python 模块的公开类和函数，展示签名、参数及源码位置，并生成可离线浏览的中文 HTML。点击符号位置可跳回对应源码行，便于快速了解模块入口和调用方式。

为示例商店的 `mini_shop.catalog` 模块生成速查页：

```sh
uv run atlas module-reference examples/mini_shop mini_shop.catalog --html /tmp/mini-shop-catalog.html
```

打开 `/tmp/mini-shop-catalog.html` 可查看 `Product`、`get_product` 等公开接口及其参数，并点击源码位置查看定义。该命令会直接读取项目源码，不要求预先生成浏览器索引；省略 `--html` 时，页面默认写入项目下的 `.atlas/module-reference/` 目录。

## 查看文件与符号的演进时间线

`atlas history file` 适合快速查看单个文件的近期提交，使用 `--limit` 控制条数；附加 `--html` 可展开各次提交的补丁。要查看一个指定提交涉及的所有文件及完整差异，可将提交哈希传给 `atlas history commit`。`atlas history view` 则适合按文件或 Python 类、函数生成可浏览的演进报告：HTML 可展开差异，并从提交跳到当前源码预览或打开本机源码文件。该命令默认直接扫描源码，也可用 `--atlas` 指定已有索引目录；文件路径会自动识别，同名符号有歧义时可传完整限定名，或用 `--kind file|symbol` 指定查询类型。`--format json` 可输出机器可读结果。

仓库附带的示例会创建一个包含三次中文提交的真实 Git 项目，分别查询文件、函数和类并生成 HTML 报告：

```sh
export TMPDIR="${TMPDIR:-/tmp}"
HISTORY_DEMO_DIR=$(mktemp -d "$TMPDIR/atlas-history.XXXXXX")
HISTORY_REPO="$HISTORY_DEMO_DIR/repository"
sh examples/history_view/setup_git.sh "$HISTORY_REPO"
atlas scan "$HISTORY_REPO" --out "$HISTORY_DEMO_DIR/index"
atlas history file src/catalog.py --repo "$HISTORY_REPO" --html "$HISTORY_DEMO_DIR/catalog-file-history.html"
atlas history view src/catalog.py --repo "$HISTORY_REPO" --atlas "$HISTORY_DEMO_DIR/index" --html "$HISTORY_DEMO_DIR/catalog-history.html"
atlas history view price_for --repo "$HISTORY_REPO" --atlas "$HISTORY_DEMO_DIR/index" --html "$HISTORY_DEMO_DIR/price-for-history.html"
atlas history view Catalog --repo "$HISTORY_REPO" --atlas "$HISTORY_DEMO_DIR/index" --html "$HISTORY_DEMO_DIR/catalog-class-history.html"
```

打开 `catalog-file-history.html` 可查看文件各次修改的完整差异；其他 HTML 报告可浏览文件、函数或类的演进时间线，并跳到当前源码预览或点击链接打开源码文件。端到端脚本会创建临时 Git 仓库、建立索引并通过真实 CLI 分别查询文件、函数和类：

```sh
export TMPDIR="${TMPDIR:-/tmp}"
HISTORY_SMOKE_DIR=$(mktemp -d "$TMPDIR/atlas-history-smoke.XXXXXX")
export UV_PROJECT_ENVIRONMENT="$HISTORY_SMOKE_DIR/venv"
export UV_CACHE_DIR="$HISTORY_SMOKE_DIR/uv-cache"
python examples/history_view/smoke.py
```

上述 HTML 位于 `$HISTORY_DEMO_DIR` 中。初始化脚本的参数用于指定示例仓库目录；重新运行整段命令会创建新的临时目录，无需清理仓库内的文件。

## 按目录查看近期代码贡献者

`atlas git-ownership` 会按指定的提交时间范围汇总本地 Git 项目的目录贡献者、提交数量和最近提交时间，并生成可按目录筛选的离线 HTML 报告。报告中的源码路径可点击打开对应文件，便于联系熟悉相关代码的贡献者。使用 `--directory` 可将统计范围限定为仓库内某个路径及其子目录；总提交数只计入至少修改了范围内文件的提交。

仓库附带一个包含多次提交的原创 Git 示例项目。生成目录贡献者报告：

```sh
sh examples/git_ownership/setup_git.sh
uv run atlas git-ownership examples/git_ownership/repository --since 2026-04-12 --until 2026-06-21 --html examples/git_ownership/repository/.atlas/git-ownership.html
uv run atlas git-ownership examples/git_ownership/repository --since 2026-04-12 --until 2026-06-21 --directory src/payments
```

打开 `examples/git_ownership/repository/.atlas/git-ownership.html` 后，可选择目录筛选并查看贡献者、提交数、最近提交时间和源码路径。`--directory` 会递归限定纳入统计的路径范围，但报告仍按变更文件的直接父目录分别分组，并在各目录内按提交数从高到低排列贡献者；不会将所选目录及其子目录合并为单一排行榜。路径使用相对于仓库根目录的正斜杠写法。若范围内没有提交，会明确显示所选目录和日期范围。时间范围使用提交时间，`--since` 和 `--until` 均按 `YYYY-MM-DD` 指定且包含当天，日期边界按运行环境的本地时区解析。

可运行真实 Git 仓库的端到端冒烟验证：

```sh
uv run python scripts/smoke_directory_contributors.py
```

## 生成可搜索的 API 路由地图

`atlas api-route-map` 根据项目代码索引提取 Python 项目中常见的 FastAPI 和 Flask 路由，展示 HTTP 方法、路径、处理函数、源码文件和定义行号。扫描器会静态解析路由声明及可确认的字面量挂载前缀，不会导入或运行项目代码。动态路径或无法静态解析的挂载会列入待确认项。

使用仓库附带的多文件 FastAPI 示例生成离线 HTML 地图。

```sh
uv run atlas api-route-map examples/route_map --format html --out .atlas/api-route-map.html
```

打开 `.atlas/api-route-map.html`，可按路径、处理函数、标签或分组搜索，也可按 HTTP 方法筛选。点击源码位置会展开对应文件并定位到处理函数定义行。页面包含所需数据和脚本，可离线打开。未指定 `--out` 时，HTML 默认写入项目目录下的 `routes.html`。

兼容命令 `atlas routes` 也可生成相同的地图，并提供终端表格、JSON 和 Markdown 输出：

```sh
uv run atlas routes examples/route_map --path products --method GET --html .atlas/api-route-map.html
uv run atlas routes examples/route_map --format markdown
uv run atlas routes examples/route_map --format json
```

`--path` 按路径片段筛选，`--method` 按 HTTP 方法筛选，`--tag` 和 `--group` 分别按标签和路由分组筛选。扫描范围是 Python 源码中可静态识别的 FastAPI 和 Flask 路由；动态表达式和路由工厂不会执行或推断。

## 查询 Python 环境变量读取位置

`config-usage` 静态识别 Python 中的 `os.getenv`、`os.environ.get` 和 `os.environ[...]`，输出读取方式、源码文件与行号，并说明默认值是源码明确写出、未提供还是无法静态判断。可以按变量名查询，也可以省略名称列出项目中识别到的变量。动态构造的变量名会单独标记，不会作为确定的配置项匹配。扫描只读取源码文本，不会导入或执行目标项目，也不会读取 `.env` 文件或当前进程的环境值。

运行本地示例，查询 `APP_PORT` 的所有读取点：

```sh
uv run codebase-atlas config-usage examples/config_usage --name APP_PORT
```

命令列出示例中的三个读取点及源码默认值。

```text
APP_PORT
  app.py:8  [os.getenv]  默认值：字面量：'8000'
  settings.py:8  [os.environ.get]  默认值：字面量：'8080'
  settings.py:13  [os.environ[]]  默认值：未提供默认表达式
```

省略 `--name` 可列出所有静态识别到的变量，并在“待人工确认的动态变量名”中单列示例的两个动态读取点。`--output` 可将中文清单保存到文件。原有 `env-map` 命令仍可生成可搜索的离线 HTML 与 Markdown 清单。

## 汇总代码待办标记

`todo-browser` 读取 `scan` 生成的索引，在一个清单中集中查看 `TODO`、`FIXME`、`HACK` 等待办注释。每项保留标记、项目相对路径、行号和源码上下文；`--tag` 可重复指定要查看的标记，`--path` 按路径片段筛选，`--keyword` 搜索注释内容。筛选可同时组合。输出支持终端表格、JSON、独立 HTML 和 Markdown；HTML 可离线打开并查看源码位置，Markdown 适合贴入 issue 或评审记录。

先扫描项目，再筛选并导出 Markdown 清单：

```sh
uv run atlas scan . --out .atlas
uv run atlas todo-browser . --atlas .atlas --tag FIXME --path src/ --keyword retry --markdown .atlas/todos.md
```

省略筛选时默认展示 `TODO`、`FIXME` 和 `HACK`。也可通过 `--format markdown` 将清单输出到终端，或用 `--html .atlas/todos.html` 生成可离线打开的页面。运行 `uv run atlas serve .atlas` 后，浏览器索引页面的“待办”视图可按标记、路径和关键词筛选；点击结果即可查看源码上下文并跳到对应文件行。`todo-map` 命令仍可用于直接扫描项目源码，兼容既有使用方式。

`todo-map` 会扫描源码文件中的 `TODO` 和 `FIXME`，按文件列出标记类别、路径、行号及所在行文本。可用重复的 `--marker` 参数追加团队自定义标记，默认标记仍会保留。终端表格适合直接查看，`--format json` 可输出机器可读报告；交互终端支持点击文件位置打开源码。离线 HTML 清单内嵌源码，点击文件与行号可展开对应文件并定位到该行。

先查看默认标记，再把团队的 `UX`、`LATER` 标记加入扫描并生成 HTML：

```sh
uv run atlas todo-map examples/todo_map/sample_app
uv run atlas todo-map examples/todo_map/sample_app --format json
uv run atlas todo-map examples/todo_map/sample_app --marker UX --marker LATER --html /tmp/todo-map.html
```

第三条命令会在终端输出清单，并将离线 HTML 写入指定路径。也可运行 `uv run atlas todo-map examples/todo_map/sample_app --format html`，默认生成 `examples/todo_map/sample_app/.atlas/todo-map.html`。用浏览器打开报告，点击条目的文件与行号即可查看对应源码。原创示例和更多运行说明见[待办标记示例](examples/todo_map/README.md)。

## 浏览数据库模型

`database-map` 会静态读取明确声明的 SQLAlchemy 和 Django 模型，不会导入应用代码或连接数据库。报告包含数据表、字段、主键、外键、可空属性和已识别的关系目标。动态或无法解析的目标会单独标记。`scan` 也会将模型图加入浏览器界面，方便搜索实体并跳转到源码定义。

附带的示例包括 SQLAlchemy 项目和 Django 应用，可使用以下命令查看 JSON、Mermaid、HTML 输出，并生成浏览器索引：

```sh
uv run atlas database-map examples/database_map/sqlalchemy --format json --out .atlas/sqlalchemy-map.json
uv run atlas database-map examples/database_map/sqlalchemy --format mermaid --out .atlas/sqlalchemy-map.mmd
uv run atlas database-map examples/database_map/django_project --format html --out .atlas/django-map.html
uv run atlas scan examples/database_map/sqlalchemy --out .atlas/sqlalchemy
uv run atlas serve .atlas/sqlalchemy
```

[数据库模型示例指南](examples/database_map/README.md)介绍 Atlas 识别的 SQLAlchemy 和 Django 声明形式及运行命令。

## 分析符号影响

`impact` 可追踪 Python 或 Rust 符号的调用方、导入方和子类关系。报告包含关联路由、相关测试、受影响文件和可点击的源码位置。可在修改代码前按符号名称发起分析：

```sh
uv run atlas impact CheckoutService --root examples/impact_report/sample_app --depth 2
uv run atlas impact CheckoutService --root examples/impact_report/sample_app --scope production --format json
uv run atlas impact CheckoutService --root examples/impact_report/sample_app --format html --output /tmp/impact.html
```

`--depth` 控制追踪的依赖层数。`--scope production` 或 `--scope tests` 可按源码文件筛选关系记录，默认 `all` 会包含两类结果。相关测试仍会作为上下文列出。报告支持终端、JSON 和独立 HTML 格式。已有脚本仍可使用项目优先的命令形式 `atlas impact PROJECT --symbol SYMBOL`。

符号优先的命令可以省略 `--root`：从 Git 仓库的任意子目录运行时，Atlas 会自动使用该仓库根目录；当前目录不在 Git 仓库中时，则只扫描当前目录。显式指定 `--root` 时仍按指定目录扫描：

```sh
cd /path/to/repo/src
uv run atlas impact CheckoutService --depth 2
```

运行 `uv run python scripts/smoke_installed_cli_subdirectory_impact.py` 可验证已安装 CLI 从 Git 根目录和两级子目录都能定位同一符号及其直接调用方，并确认查询不修改源码、暂存区或 `HEAD`。

可以通过附带的示例项目体验分析流程：

```sh
uv run atlas scan examples/impact_report/sample_app --out /tmp/impact-index
uv run atlas impact CheckoutService --root examples/impact_report/sample_app --depth 2
uv run atlas impact CheckoutService --root examples/impact_report/sample_app --format html --output /tmp/impact.html
```

打开 `/tmp/impact.html`，可从结账服务跳转到接口、继承实现、定价依赖和测试。示例中还包含一个 Rust 函数供符号查询。

也可以使用附带的迷你商店项目浏览模块和符号关系：

```sh
uv run atlas scan examples/mini_shop --out .atlas
uv run atlas serve .atlas
```

请求由 `fastapi_example.main.get_item` 处理，它会调用 `fastapi_example.catalog.lookup_item`。在浏览器的“路由”视图中搜索 `/api/items/{item_id}` 并选择 `get_item`，即可查看其源码；选择本地调用列表中的 `lookup_item` 可打开辅助函数。

Atlas 的浏览器索引也会识别示例中的 Flask 蓝图路由。可生成索引并启动本地浏览器：

```sh
uv run atlas scan examples/flask_example --out /tmp/flask-atlas
uv run atlas serve /tmp/flask-atlas
```

Flask 请求由 `flask_example.app.get_item` 处理，并调用 `flask_example.catalog.lookup_item`；蓝图注册会添加 `/api` 前缀。交互式“路由”视图可从处理函数跳转至源码。本节只验证静态索引；如需发送运行时请求，请按示例项目自身的启动方式另开终端运行服务后再使用 `curl`。

## 追踪符号影响

`impact` 会为 Python 项目建立索引，并沿着静态解析出的调用者和被调用函数追踪影响。报告将符号链接到源码行，列出调用者可到达的 HTTP 路由，并查找覆盖目标符号或其邻近符号的测试文件。

```sh
uv run atlas impact examples/impact_explorer/sample_app --symbol CheckoutService --depth 2
uv run atlas impact examples/impact_explorer/sample_app --symbol CheckoutService --direction outgoing --format json
```

使用 `--direction incoming` 仅追踪调用者，使用 `outgoing` 追踪被调用函数；还可通过 `--package`、`--file-type` 和 `--kind` 缩小范围，或用 `--changed` 选择相对索引 Git `HEAD` 发生变化的工作区文件。浏览器中的影响分析也支持这些筛选项，并提供可点击的调用者、被调用函数、受影响路由、相关测试和源码位置。

也可以用内置迷你商店示例浏览模块和符号关系：

```sh
uv run atlas scan examples/mini_shop --out .atlas
uv run atlas serve .atlas
```

浏览器服务仅在运行它的本机提供访问。索引包含用于源码导航的代码片段；如果源仓库是私有的，请妥善保管生成的索引目录。

## 变更审查地图

`change-review-map` 比较 Git 基准版本与当前工作区，按文件列出变更的 Python 函数、类、方法及可静态解析的直接调用位置。命令会临时建立索引，无需先运行 `scan`；只分析已跟踪文件（含已暂存和未暂存改动），不包含未跟踪文件。用 `--repo` 指定本地 Git 仓库；`--base` 接受提交、分支或标签，默认为 `HEAD`。

可重复使用 `--file`，按仓库相对路径筛选差异文件；调用者仍从整个仓库索引查找，指定未变更文件会报错。默认输出 Markdown，可用 `--format json` 输出 JSON。`--output` 必须位于待分析仓库及其 Git 元数据目录之外；省略时在终端查看报告。运行 `atlas change-review-map --help` 可查看完整参数。

安装完成后，在同一终端的仓库根目录运行以下命令。示例会创建临时 Git 仓库，然后把 `feature` 分支里的折扣修改带到 `main` 分支的工作区。[安装步骤](#在新机器上安装)

```sh
ATLAS_REVIEW_REPO=$(mktemp -d "$ATLAS_DEMO_DIR/review-repo.XXXXXX")
sh examples/change_impact/setup_git.sh "$ATLAS_REVIEW_REPO"
git -C "$ATLAS_REVIEW_REPO" switch --quiet main
git -C "$ATLAS_REVIEW_REPO" restore --source feature -- src/shop/pricing.py

atlas change-review-map --repo "$ATLAS_REVIEW_REPO" --base HEAD \
  --output "$ATLAS_DEMO_DIR/change-review-map.md"
atlas change-review-map --repo "$ATLAS_REVIEW_REPO" --base HEAD \
  --file src/shop/pricing.py --format json --output "$ATLAS_DEMO_DIR/change-review-map.json"
```

打开 `$ATLAS_DEMO_DIR/change-review-map.md`，在“直接影响位置”中可找到 `calculate_discount` 的定义 `src/shop/pricing.py:1`，以及 `build_invoice` 中的调用点 `src/shop/checkout.py:5`。JSON 的 `impacts[].callers` 也提供调用者名称、模块、路径、行号和调用语句，便于脚本读取。

没有已跟踪差异时，报告显示“没有发现已跟踪文件的变更。”；“未发现直接调用者。”仅表示索引未解析到直接调用，不代表符号未使用或改动没有风险。非 Python 文件、解析失败或未进入静态索引的文件会保留差异并说明分析限制。新增或修改符号的调用位置来自 `working-tree` 快照，删除符号使用 `base` 快照；结果不追踪多层调用链，也不完整覆盖反射、动态派发等运行时关系。

可在已激活的虚拟环境中运行冒烟脚本，验证真实 Git 差异、CLI 报告和导出前后的工作区状态。

```sh
TMPDIR="$ATLAS_DEMO_DIR" python scripts/smoke_change_review_map.py
TMPDIR="$ATLAS_DEMO_DIR" python scripts/smoke_changed_symbol_impact.py
```

## 审查拉取请求

`review` 会比较两个已提交的 Git 树，并依据变更符号的调用者、导入者、公开入口和附近测试对审查风险排序。它直接读取两个版本，因此可在当前工作区中比较任意分支、标签或提交。已删除符号的分析会使用基准版本中的调用者和源码位置。

试用示例商店：创建本地示例分支，并查看 Atlas 将分析的差异：

```sh
# 首次使用全新工作区时初始化示例仓库
sh examples/sample-project/setup_git.sh
git -C examples/sample-project diff --stat main feature
uv run atlas review --repo examples/sample-project --base main --head feature --html /tmp/review.html
```

打开 `/tmp/review.html`，在“变更文件”中选择 `checkout`，再沿 `sample_shop.api.place_order` 跳转到调用它的代码行。Atlas 还会列出附近测试 `tests/test_checkout.py`。附近测试是根据文件命名或调用关系找到的审查线索。命令也会在终端打印审查清单；添加 `--markdown /tmp/review.md` 可将清单保存为 Markdown 文件，便于附在拉取请求中。

### 定位变更行对应的符号

完成上面的示例仓库初始化后，可逐行查看两个 Git 版本之间新增和删除的代码，以及这些变更行所属的 Python 符号：

```sh
uv run atlas git-changed-symbols --repo examples/sample-project --base main --head feature
```

命令按 `base` 到 `head` 的顺序比较提交，可用 `--format json` 输出 JSON，或用 `--output PATH` 将报告保存到文件。符号定位会显示名称、类型和源码位置；无法映射到符号的变更行也会列出。

### 为变更文件查找相关测试

`changed-files-test-map` 根据 Git 改动文件，通过静态引用、导入或文件名匹配查找相关 Python 测试，不保证覆盖全部相关测试。可检查当前工作区，也可比较两个提交，默认在终端显示摘要：

```sh
atlas changed-files-test-map --repo . --working-tree
atlas changed-files-test-map --repo . --base HEAD~1 --head HEAD
```

可重复使用 `--file PATH` 筛选本次差异中的文件，路径相对于仓库根目录；使用 `--markdown PATH` 将报告导出为 Markdown，终端摘要仍会显示。

```sh
atlas changed-files-test-map --repo . --working-tree --file src/codebase_atlas/cli.py --markdown changed-tests.md
```

## 比较 Git 提交的模块影响

`atlas impact --base BASE --head HEAD` 比较两个本地 Git 提交的模块影响。`BASE` 和 `HEAD` 都可使用提交哈希、分支或标签；显式指定 `--head` 表示只读取该目标提交树，不把工作区内容混入结果。命令不需要先运行 `scan`，也不读取或更新已有 Atlas 索引；分析不会切换分支、修改工作区或访问网络。

先按[安装与快速开始](#安装与快速开始)激活已安装 Atlas 的虚拟环境，再复制以下命令。示例只在 `$TMPDIR` 下创建一个包含两次提交的小型 Git 仓库，不修改全局 Git 配置：

```sh
export TMPDIR="${TMPDIR:-/tmp}"
IMPACT_REPO=$(mktemp -d "$TMPDIR/atlas-impact.XXXXXX")
git init --quiet "$IMPACT_REPO"
mkdir -p "$IMPACT_REPO/app"
printf '' > "$IMPACT_REPO/app/__init__.py"
cat > "$IMPACT_REPO/app/pricing.py" <<'PY'
def price():
    return 100
PY
cat > "$IMPACT_REPO/app/service.py" <<'PY'
from app.pricing import price

def checkout():
    return price()
PY
cat > "$IMPACT_REPO/app/api.py" <<'PY'
from app.service import checkout

def handle():
    return checkout()
PY
git -C "$IMPACT_REPO" add app
git -C "$IMPACT_REPO" -c user.name='Atlas 示例' -c user.email='atlas@example.invalid' -c commit.gpgsign=false commit --quiet -m '新增价格与结账模块'
BASE=$(git -C "$IMPACT_REPO" rev-parse HEAD)
printf 'def price():\n    return 120\n' > "$IMPACT_REPO/app/pricing.py"
git -C "$IMPACT_REPO" add app/pricing.py
git -C "$IMPACT_REPO" -c user.name='Atlas 示例' -c user.email='atlas@example.invalid' -c commit.gpgsign=false commit --quiet -m '调整价格'
atlas impact "$IMPACT_REPO" --base "$BASE" --head HEAD
atlas impact --root "$IMPACT_REPO" --base "$BASE" --head HEAD
```

两条 `impact` 命令比较相同的提交。也可以进入目标 Git 仓库后直接运行 `atlas impact --base BASE --head HEAD`，省略仓库路径。对自己的项目运行时，将 `BASE`、`HEAD` 换成实际存在的本地版本；命令不会自动获取远程分支。

### 比较 Git 基准与当前工作区

省略 `--head` 时，`atlas impact --base BASE` 将指定基准与当前工作区比较，适合分析尚未形成提交的改动；例如在自己的仓库根目录运行：

```sh
atlas impact --base HEAD
```

结果按工作区源码构建目标模块依赖图，不需要切换分支或先生成索引。Python、Rust 文件可映射为模块并参与直接、间接依赖分析；README 等无法映射到模块的文件会单独列为未匹配，不能据此断言它没有行为影响。该分析是静态模块依赖检查，不执行项目代码或构建，不等同于函数调用链、运行时追踪或完整测试影响分析；动态导入、反射和运行时构造的依赖可能无法识别。工作区没有相对基准的改动时，报告会显示未检测到变更文件。

可复制运行仓库内的 Python、Rust、无关文件和干净工作区示例（详情见[Git 变更影响示例](examples/git_change_impact/README.md)）：

```sh
sh examples/git_change_impact/setup_git.sh
atlas impact examples/git_change_impact/repository --base HEAD
```

示例初始化脚本在仓库内创建小型 Git 仓库，并留下未提交的 Python、Rust 和说明文件改动；第二条命令将它们与 `HEAD` 比较。运行 `git -C examples/git_change_impact/repository restore .` 后再次运行同一命令，可查看空工作区结果。此示例目录已加入 `.gitignore`。

默认输出文本报告；可用 `--format json` 或 `--format markdown` 切换格式，并用 `--output PATH` 写入文件。提交比较不支持 HTML，也不能与 `--symbol`、`--depth`、`--scope` 等符号查询选项混用。

阅读结果时，区分三类信息：

- **直接变更模块**：由提交差异中的文件映射到目标提交树中的模块；示例为 `app.pricing`。
- **受影响模块及依赖链**：沿反向依赖查找谁使用了变更模块。示例中 `app.service` 是直接依赖者，`app.api` 是间接依赖者，依赖链为 `app.api → app.service → app.pricing`；箭头表示“导入方 → 被导入模块”，不是调用发生的时间顺序。
- **删除或无法映射的文件**：单独报告；删除文件不在目标提交依赖图中，不推断其删除前的下游影响，重命名按删除和新增分别处理。非源码文件及静态扫描无法识别的路径会标为未匹配；未匹配不等于没有影响。

这是目标提交快照上基于现有 Python、Rust 解析能力的静态模块依赖分析，不是完整的函数调用分析或运行时追踪，也不会自动推断完整测试集。动态导入、反射、外部调用方及目标树中已消失的依赖关系可能缺失；请结合差异、测试和人工审查判断真实影响。原有 `atlas impact SYMBOL --root PROJECT` 与 `atlas impact PROJECT --symbol SYMBOL` 仍用于符号影响查询；下面的 `change-module-impact` 则使用已有索引，三种入口不要混淆。

在源码仓库根目录、已激活安装环境的终端中，可通过真实 CLI 运行端到端冒烟：

```sh
python scripts/smoke_git_change_impact.py
```

## 比较 Git 版本的模块依赖边

`revision-dependency-diff` 在临时目录分别扫描 `--base` 和 `--head` 指定的本地 Git 提交树，比较两个版本中静态识别到的模块依赖边，列出新增边、移除边和未分析文件。边的方向是“依赖方模块 → 被依赖模块”，帮助审查这次提交新增了哪些模块耦合、移除了哪些耦合。命令不需要先运行 `scan`，也不读取或更新已有 Atlas 索引；分析过程不会切换分支、改写工作区源码或访问网络，未提交、已暂存和未跟踪的文件不会混入版本比较。

### 安装与运行

先按[安装与快速开始](#安装与快速开始)安装 Atlas 并激活虚拟环境，需要 Python 3.10 或更新版本和 Git。`--repo` 指定目标 Git 仓库，`--base` 与 `--head` 都必填，可以是本地可解析的提交哈希、分支或标签；命令不会自动获取远程分支。

```sh
atlas revision-dependency-diff --repo /path/to/repo --base main --head feature
atlas revision-dependency-diff --repo /path/to/repo --base main --head feature \
  --format markdown --out /tmp/revision-dependency-diff.md
```

将 `/path/to/repo`、`main` 和 `feature` 换成目标仓库路径及实际存在的本地版本。使用 uv 时，在 Atlas 源码仓库根目录将命令前缀改为 `uv run atlas`。比较当前仓库最近两次提交，可使用 `--repo . --base HEAD~1 --head HEAD`；仓库只有一次提交时，应改用其他实际存在的版本。

输出默认为终端文本；`--format markdown` 生成 Markdown，省略 `--out` 时打印到终端，指定 `--out PATH` 时创建父目录并写入文件。报告按新增和移除分别列出两端模块 ID、项目相对路径、关系类型及可用的源码行证据。新增边的证据来自目标版本，移除边的证据来自基准版本。例如，某次提交为 `app/api.py` 增加了到 `app/service.py` 的导入，Markdown 报告的核心内容如下：

```markdown
# Git 版本依赖边差异

比较：`main`（`基准提交哈希`） → `feature`（`目标提交哈希`）

## 新增依赖边（1）

- `app.api`（`app/api.py`） → `app.service`（`app/service.py`）；类型：import
  - 证据：`app/api.py:1`

## 移除依赖边（0）

- 无。

## 未分析文件（0）

- 无。
```

### 与既有影响查询的区别

| 命令 | 回答的问题 | 分析依据 |
| --- | --- | --- |
| `revision-dependency-diff` | 两个版本新增、移除了哪些模块依赖边？ | 分别扫描两个提交树，再比较依赖图；不需要预建索引 |
| `impact --base BASE [--head HEAD]` | 基准到工作区（省略 `--head`）或目标提交有哪些模块影响？ | Git 文件差异与 Python、Rust 静态模块依赖；不需要预建索引 |
| `change-module-impact` | 指定文件、工作区或版本差异会影响哪些下游模块？ | Git 文件差异或 `--file`，沿已有 Atlas 索引查找依赖路径 |
| `change-impact-query` | 文件、符号或已跟踪的工作区改动有哪些直接调用方和受影响模块？ | 已有 Atlas 索引中的符号、调用与模块关系 |

例如，只修改函数中的返回值时，模块仍可能出现在 `impact` 的影响范围中，但 `revision-dependency-diff` 可以没有新增或移除的依赖边。新增边也不表示完整的受影响代码清单；如需沿变更模块反向追踪影响，请使用相应的影响查询。

### 支持语言与限制

本命令支持 Python（`.py`）和 Rust（`.rs`）中 Atlas 可静态解析的项目内模块关系，将已解析导入以及已解析、非启发式的静态符号引用（如调用）聚合为模块边。边以“依赖方、被依赖模块”这一有向模块对比较；导入位置移动、重复导入数量改变或同一模块对的关系类型改变，不会单独形成新增或移除边。

动态导入、反射、插件注册、条件运行时加载等关系可能无法识别，报告不等同于完整调用链或运行时追踪。对于检查范围内可识别的源码，未支持语言、解析失败或未收录情况会按 `base`、`head` 分别列入“未分析文件”，并说明原因；这些文件不会被视为“没有依赖”，解析失败或语言变化导致不确定的边也不会作为确定增删报告。项目外部依赖、未纳入提交树的生成文件、排除目录和符号链接等不保证覆盖。没有新增或移除边表示未观察到可确定的有向模块对增删；请结合未分析文件清单、Git 差异和测试复核。

在 Atlas 源码仓库根目录可运行真实 Git/CLI 冒烟脚本，验证两个提交的依赖边变化、Markdown 导出和工作区只读：

```sh
python scripts/smoke_revision_dependency_diff.py
```

## 查看 Git 改动影响

`change-impact` 根据 Git 差异定位变更涉及的函数，列出这些函数的定义位置、静态解析到的直接调用点和相关模块，并在终端摘要与离线 HTML 报告中显示源码路径和行号。可以比较任意两个提交、分支或标签，也可以分析当前工作区中尚未提交的改动：

```sh
export TMPDIR="${TMPDIR:-/tmp}"
CHANGE_DEMO_DIR=$(mktemp -d "$TMPDIR/atlas-change-impact.XXXXXX")
sh examples/change_impact/setup_git.sh "$CHANGE_DEMO_DIR/repository"
atlas change-impact --repo "$CHANGE_DEMO_DIR/repository" --base main --head feature --html "$CHANGE_DEMO_DIR/change-impact.html"
atlas change-impact --repo /path/to/repo --working-tree --html "$CHANGE_DEMO_DIR/worktree-impact.html"
atlas change-impact --repo /path/to/repo --working-tree --file src/service.py --file src/api.py
```

示例命令初始化附带的小型 Git 项目，比较 `main` 到 `feature` 的提交差异。报告应列出变更函数 `shop.pricing.calculate_discount`、直接调用者 `shop.checkout.build_invoice`，以及两个模块摘要。HTML 中点击源码位置会跳到报告内嵌的源码摘录，并显示仓库相对路径和准确行号；新增或修改符号取目标版本源码，删除符号及其调用者取基准版本源码，因此无需先切换到报告涉及的提交。调用者仅列出 Atlas 静态解析到该符号的直接调用点，不追踪多层调用链，也无法完整覆盖反射、动态派发等运行时关系。工作区模式会比较 `HEAD` 与当前工作区，包含已修改、已暂存和未跟踪的源码文件。可重复指定 `--file 相对路径`，只分析列出的差异文件。无差异时会提示“没有发现差异文件。”；若改动没有可识别的函数或模块符号，则会明确提示。完整示例与端到端冒烟命令见[Git 改动影响示例](examples/change_impact/README.md)。

## 分别分析暂存与未暂存改动

`atlas working-tree-impact --repo PATH --scope staged` 比较 `HEAD` 和 Git 暂存区，为提交前审查列出暂存改动和直接引用变更模块的位置。要把新文件纳入报告，请先用 `git add` 暂存。省略 `--atlas` 即可直接分析 Git 暂存快照，无需运行 `scan`。即使仓库里已有 `.atlas`，报告仍直接从暂存快照读取源码和模块关系。

```sh
REPO=/path/to/repo
report_dir=$(mktemp -d "${TMPDIR:-/tmp}/atlas-staged-review.XXXXXX")
atlas working-tree-impact --repo "$REPO" --scope staged --output "$report_dir/review.md"
```

终端和 Markdown 都显示引用模块、仓库相对路径、暂存快照行号和引用语句。未暂存编辑可能使工作区的行号偏移，可用 `git -C "$REPO" show ":相对路径"` 查看暂存源码。对已删除模块，命令用 `HEAD` 中的模块信息查找暂存快照里仍引用旧模块的语句。Git 识别到重命名时，报告以 `R` 同时列出新旧路径，并检查对新模块和旧模块的引用。

报告列出可静态解析的 Python `import` 和 Rust `use` 等直接模块引用，动态导入、运行时派发和间接依赖可能超出分析范围。遇到不支持的文件类型、无法解析的源码、符号链接或子模块等情况，报告会标明未分析原因。没有暂存改动时，命令会提示“没有发现暂存文件。”。

命令以只读方式分析仓库。可选的 `--output` 将 Markdown 同时写到被分析仓库和 Git 元数据目录之外。可在临时仓库里复现暂存与工作区行号差异。[暂存审查示例](examples/staged_review/README.md)

运行 `uv run python scripts/smoke_atlas_staged_review.py` 可验证无预建索引时的暂存改动、直接引用位置、Markdown 导出和 Git 只读性。

### 使用已有索引检查符号影响

`staged --atlas INDEX` 使用对应 `HEAD` 的旧侧 Atlas 索引检查 Python 符号及其直接调用者。`unstaged` 比较 Git 暂存区与工作区，读取对应 Git 暂存快照的索引，默认使用仓库下的 `.atlas`，也可通过 `--atlas INDEX` 指定索引目录或 `index.json`。按差异旧侧的行号查找符号时，索引应由该侧的源码快照预先生成。若 Git 暂存区与 `HEAD` 相同，两个范围可共用同一索引。

```sh
REPO=/path/to/repo
INDEX_HEAD=/tmp/atlas-index-head
INDEX_STAGED=/tmp/atlas-index-staged
atlas working-tree-impact --repo "$REPO" --scope staged --atlas "$INDEX_HEAD"
atlas working-tree-impact --repo "$REPO" --scope unstaged \
  --atlas "$INDEX_STAGED" --output /tmp/unstaged-impact.md
```

在 Atlas 源码仓库中运行以上示例时，可用 `uv run atlas` 代替 `atlas`。使用已有索引时，`--output` 还需指向 Atlas 索引目录之外。索引模式将重命名按旧路径删除（`D`）和新路径新增（`A`）分别报告。删除和重命名旧路径的符号及其调用方来自索引对应的旧快照，未收录的新路径会标明无法映射。所选范围没有改动时，索引模式会提示“没有发现差异文件。”。

运行 `uv run python scripts/smoke_working_tree_impact.py` 可在临时 Git 仓库中用真实 Atlas CLI 验证暂存和未暂存基线、行号与源码片段、删除和不支持文件、无改动提示及 Markdown 输出；脚本同时确认分析前后工作树和 Git 索引保持不变。

运行 `uv run python scripts/smoke_removed_renamed_impact.py` 可验证删除文件与重命名旧路径的定义和静态直接调用方、新路径未收录时不推断符号对应关系，以及 staged/unstaged 各自使用正确旧侧索引和终端/Markdown 报告。

## 查询变更文件的模块影响

`change-module-impact` 根据指定文件或 Git 差异，沿着已索引的模块依赖图查找下游影响。命令不会自动扫描项目，运行前需要为同一个仓库建立 Atlas 索引。默认读取仓库下的 `.atlas/index.json`，也可通过 `--atlas INDEX` 指定索引目录或 `index.json` 文件。索引应对应待分析仓库的源码快照。

命令必须选择一种变更来源。可重复传入 `--file PATH` 指定仓库内文件，使用 `--working-tree` 检查 `HEAD` 到当前工作区的差异，或同时传入 `--base BASE --head HEAD` 比较两个提交、分支或标签。`PATH` 可以是仓库相对路径；`--working-tree` 还会纳入符合 Git 忽略规则之外的未跟踪文件。

输出格式默认为终端文本。`--format text` 输出适合人工阅读的文本，`--format json` 输出包含 `changed_files`、`changed_modules`、`unmatched_files` 和 `impacts` 的 JSON 对象，`--format markdown` 保留 Markdown 报告格式。省略 `--out` 时报告写到终端；指定 `--out PATH` 时会创建父目录并写入报告。

首次使用前先为目标仓库建立索引。以下示例展示直接指定文件、分析工作区，以及比较 Git 版本并分别输出文本、JSON 和 Markdown：

```sh
atlas scan /path/to/repo --out /path/to/repo/.atlas
atlas change-module-impact --repo /path/to/repo --file src/service.py --file src/api.py
atlas change-module-impact --repo /path/to/repo --working-tree
atlas change-module-impact --repo /path/to/repo --base main --head feature --format text
atlas change-module-impact --repo /path/to/repo --base main --head feature --format json --out module-impact.json
atlas change-module-impact --repo /path/to/repo --base main --head feature --format markdown --out module-impact.md
# 兼容别名：compare-ref-impact
atlas compare-ref-impact --repo /path/to/repo --base main --head feature --format json
```

文本报告会列出变更文件、匹配模块、未匹配文件、受影响下游模块和每条依赖路径。例如，修改 `app/pricing.py` 后，依赖链可能显示为 `app.api → app.checkout → app.pricing`。JSON 报告中的 `impacts` 数组按模块记录 `module`、触发影响的 `changed_module` 和从下游模块回溯到变更模块的 `path`，便于脚本继续处理。

参数和路径错误会以非零状态退出。指定的索引文件不存在时，错误会提示“索引文件不存在”并给出 `scan` 命令；`--file` 指向不存在的文件时会提示“文件不存在”；路径位于仓库之外时会提示该文件必须位于仓库内。`--file`、`--working-tree`、`--base` 和 `--head` 之间的组合不符合上述规则时，命令会直接报告参数错误。输入文件存在但没有被索引为模块时，命令仍会成功，并在报告的“未匹配文件”中列出该路径；没有下游依赖时会显示“未发现依赖变更模块的下游模块。”。

运行 `uv run python scripts/smoke_compare_ref_impact.py` 可在临时 Git 仓库中使用真实提交和分支验证基准/目标版本比较，并覆盖空差异、无效 ref 和未匹配路径；脚本还会确认分析前后工作区与 Git 索引状态保持不变。

## 查询文件、符号或工作区变更的影响范围

`atlas change-impact-query --repo PROJECT (--file PATH | --symbol NAME | --working-tree) [--atlas INDEX] [--markdown REPORT.md]` 根据本地 Atlas 静态索引查询影响范围。`--file` 接受项目相对路径或项目内文件的绝对路径，报告该文件的直接调用方和受影响模块；`--symbol` 使用符号名称或限定名，报告该符号的直接调用者和相关模块；`--working-tree` 查询 Git 工作区中已跟踪文件相对于 `HEAD` 的改动，将暂存与未暂存差异合并并按文件路径去重。未跟踪文件不在分析范围内。

对于删除路径（无论直接用 `--file` 指定，还是由 `--working-tree` 发现），查询会按删除前已有的 Atlas 索引分析，因此即使源码文件已经不存在，仍可列出索引中的符号和调用方。重命名（包括暂存的重命名）会同时列出旧路径和新路径：旧路径的调用方来自现有 Atlas 索引；新路径若尚未收录，会显示 `该文件未收录于现有 Atlas 索引，无法分析：PATH。请先运行 scan 更新索引后重试。`。只有索引中已有且可静态解析的路径和关系才能提供符号级影响。

命令依赖 `scan` 建立的静态索引，不会自动扫描或刷新索引；默认读取仓库下的 `.atlas`，也可用 `--atlas INDEX` 指定索引目录或 `index.json` 文件。`--working-tree` 要求 `PROJECT` 是 Git 仓库；没有已跟踪改动时会提示“当前工作区没有已跟踪文件的改动。”，非 Git 仓库时会说明如何检查仓库路径或初始化 Git，并以非零状态退出。查询只读取 Git 状态、源码和索引，不会修改源码、索引、暂存区或提交历史；只有显式指定 `--markdown REPORT.md` 时才会写入该报告文件。

报告中的三类结果含义不同：

- **目标符号**：`--file` 会汇总该文件的全部已索引符号，列出限定名、定义路径和行号，不只选择其中一个函数，也不按 Git 差异筛选符号；`--symbol` 则只查询匹配的单个符号。
- **直接调用方**：合并对目标符号的已静态解析调用，列出调用者名称及调用位置的文件路径、行号；仅包含 `resolved=true` 且 `confidence=static` 的调用记录，不会递归展开调用者的调用者。
- **受影响模块**：从目标文件所属模块沿模块依赖图反向查找依赖者，不包含目标模块本身。含直接调用记录的模块标记为“直接调用方”，经多跳依赖到达的模块标记为“传递依赖”；只有一跳模块依赖、未发现目标符号直接调用的模块标记为“依赖模块”。这是模块级范围，不代表其中每个函数都会受到影响。

在项目目录中复制运行以下命令，可在提交前检查暂存和未暂存改动合并后的影响；若索引不在默认位置，再添加 `--atlas INDEX`：

```sh
atlas change-impact-query --repo . --working-tree
```

如果从仓库的子目录运行，`--repo` 仍按当前工作目录解析；例如从 `src` 目录查询整个仓库的工作区改动：

```sh
cd /path/to/repo/src
atlas change-impact-query --repo .. --working-tree
```

此时省略 `--atlas` 会读取 `/path/to/repo/.atlas`。如果改用 `--file`，以下两种写法等价；相对路径仍须相对于仓库根目录，而不是当前子目录：

```sh
atlas change-impact-query --repo .. --file src/service.py
atlas change-impact-query --repo .. --file /path/to/repo/src/service.py
```

下面使用仓库自带的调用者示例，先索引项目，再分别查询文件和符号影响：

```sh
uv run atlas scan examples/callers/project --out .atlas/change-impact-query
uv run atlas change-impact-query --repo examples/callers/project \
  --file sample_store/pricing.py --atlas .atlas/change-impact-query
uv run atlas change-impact-query --repo examples/callers/project \
  --symbol sample_store.pricing.calculate_discount \
  --atlas .atlas/change-impact-query --markdown .atlas/change-impact-query/discount-impact.md
```

上述 `--markdown` 命令会把报告写入 `.atlas/change-impact-query/discount-impact.md`。以仓库自带示例为例，报告的核心内容如下：

```markdown
# 变更影响：sample_store.pricing.calculate_discount

目标文件：`sample_store/pricing.py`

## 目标符号（1）
- `sample_store.pricing.calculate_discount`（`sample_store/pricing.py:4`）

## 直接调用方（1）
- `sample_store.checkout.build_invoice`（`sample_store/checkout.py:8`）

## 受影响模块（4）
- `sample_store.__main__`（`sample_store/__main__.py`；传递依赖）
- `sample_store.api`（`sample_store/api.py`；传递依赖）
- `sample_store.checkout`（`sample_store/checkout.py`；直接调用方）
- `sample_store.orders`（`sample_store/orders.py`；传递依赖）
```

上例中的 `sample_store.api` 经其他模块依赖定价模块，因此出现在“受影响模块”中；这不会使 `sample_store.api.checkout_route` 成为 `calculate_discount` 的直接调用方。模块依赖图还会考虑已解析的导入关系，因此即使没有发现直接符号调用，也可能列出受影响模块。

符号和直接调用关系主要针对已索引的 Python 源码。Rust 文件可以被 `scan` 索引并参与受影响模块的依赖范围。索引中的 `static` 仅表示静态规则能够匹配调用目标，不是运行时执行过该调用的证据；`heuristic` 表示启发式候选（例如部分 `self.method()` 或 `cls.method()` 匹配），即使同时标为 `resolved=true`，也不会计入本查询的直接调用方；`unresolved` 表示尚未解析出目标，同样不会作为已确认调用列出。

报告中没有列出的关系不能证明“没有影响”，“暂无已静态解析的直接调用方”也不代表符号未被使用或可以安全删除。反射、动态导入、运行时回调、动态派发和项目外部调用可能无法识别；工作区查询也只能分析索引中已有的关系。索引不会自动随源码变化更新；若需刷新，请单独运行 `scan`（或更新索引），再查询，并结合源码审阅、相关测试或运行时证据确认实际影响。

## 开发

在干净环境中准备 Python 3.10 或更新版本和 uv，然后在仓库根目录运行以下命令。虚拟环境、Python 下载与缓存均放在 `$TMPDIR` 下，不在仓库创建 `.venv`。同步会安装项目及 `pytest`、`ruff` 开发依赖；后续命令复验 CI 的测试、恢复冒烟、代码检查和构建步骤。恢复冒烟在临时目录创建 Python 源码，调用 `atlas scan` 建立索引，再通过 `atlas search` 核对函数定义的文件路径和行号。

构建依赖与网络不可用时的处理见[构建依赖与网络不可用时恢复](#构建依赖与网络不可用时恢复)。

```sh
export TMPDIR="${TMPDIR:-/tmp}"
ATLAS_DEV_DIR=$(mktemp -d "$TMPDIR/atlas-dev.XXXXXX")
export UV_PROJECT_ENVIRONMENT="$ATLAS_DEV_DIR/venv"
export UV_CACHE_DIR="$ATLAS_DEV_DIR/uv-cache"
export UV_PYTHON_INSTALL_DIR="$ATLAS_DEV_DIR/python"
uv sync --frozen --dev
. "$UV_PROJECT_ENVIRONMENT/bin/activate"
uv run pytest
uv run python scripts/smoke_ci_recovery.py
uv run python scripts/smoke_removed_renamed_impact.py
uv run python scripts/smoke_git_change_impact.py
uv run ruff check .
uv run ruff format --check .
uv build
```

安装完成后，可运行以下恢复冒烟脚本。脚本会在临时项目中通过正式 CLI 运行 `traceback`，并核对源码导航结果中的文件路径和行号。

```sh
uv run python scripts/smoke_atlas_format_ci_recovery.py
```

以下冒烟脚本通过命令行入口验证临时项目。增量刷新冒烟会实际调用 CLI 建立索引、查询符号、修改文件并刷新索引，再次查询以确认文件路径、符号和源码均已更新。其他脚本检查索引搜索结果的源码位置，以及多文件符号调用路径中的上下游关系、行号和调用语句：

```sh
uv run python scripts/smoke_incremental_index_refresh.py
uv run python scripts/smoke_current_pytest_recovery.py
uv run python scripts/smoke_symbol_call_path.py
uv run python scripts/smoke_atlas_current_cli_recovery.py
```

要验证新构建的 wheel 能否在源码仓库外干净安装并首次使用 CLI（不依赖仓库路径或 `PYTHONPATH`），运行：

```sh
uv run python scripts/smoke_installed_cli_first_use.py
```

要从当前源码构建 wheel，在独立环境中安装，并从仓库外验证正式 `atlas` 入口的简体中文帮助、扫描和两提交变更影响查询（包含被修改模块、直接引用方及无关模块排除），运行：

```sh
uv run python scripts/smoke_atlas_clean_install.py
```

要验证安装后的 `atlas direct-callers` 能否准确输出目标函数及真实调用位置的源码文件、行号和调用语句，运行：

```sh
uv run python scripts/smoke_atlas_direct_callers.py
```

此冒烟会构建 wheel，在仓库外的独立环境中安装，并通过正式 `atlas` 命令查询仓库自带的直接调用者样例；若找不到 `atlas`，请先确认已激活安装环境且其 `bin` 目录位于 `PATH`，再从仓库根目录运行上述命令。
