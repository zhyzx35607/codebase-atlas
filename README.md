# Codebase Atlas

Codebase Atlas 可在本机为 Python 项目生成可点击的代码地图。它索引模块、类、函数、导入关系、可静态解析的引用，以及可静态发现的 FastAPI 和 Flask 路由。浏览器界面支持搜索、源码定位、依赖关系和变更影响分析。项目源码不会上传。

## 安装与快速开始

安装 uv 和 Python 3.10 或更新版本。在本仓库中安装项目后，为目标项目生成索引并启动本地浏览器：

```sh
uv sync
uv run atlas scan ./project --out .atlas
uv run atlas serve .atlas
```

打开 `serve` 打印的本地地址，即可搜索符号或路由、查看源码，并沿依赖关系和影响视图了解相关代码。无法解析或通过启发式方法发现的引用会与静态解析结果区分显示。

## 生成环境变量配置指南

`env-guide` 扫描 Python 源码中的 `os.getenv`、`os.environ.get` 和 `os.environ[...]` 读取，合并重复变量并链接到源码行。它会展示源码中的字面量默认值，生成终端清单、可点击的 HTML 指南和可编辑的 `.env.example`。扫描只读取 Python 源码，不读取当前进程环境或已有 `.env`；无法静态确定的动态变量名会明确标注。

```sh
uv run atlas env-guide examples/env_guide --output .tmp/env-guide
```

打开 `.tmp/env-guide/index.html` 并点击源码位置即可查看对应文件和行号。`.env.example` 使用占位值，可编辑后用于本地开发。

## 查找重复代码

`duplicates` 面向 Python 源文件，通过分词后的连续代码片段查找重复代码。终端结果按片段令牌数排序，并显示每处文件路径和起止行号。可以调整最小代码令牌数，并排除指定目录。命令只生成报告，不会改写源码。

```sh
uv run atlas duplicates ./project --min-tokens 30 --exclude .venv --exclude build --html /tmp/duplicates.html
```

HTML 报告是可离线打开的独立文件。每组结果并排显示原始代码片段、项目内文件路径和起止行号，并区分源码完全相同的片段与仅在忽略空白后相同的片段。检查报告时，可以按路径和行号回到源码，核对重复代码是否需要同步维护。

仓库附带一个小型原创项目，包含完全重复的函数、仅空白格式不同的代码、逻辑相近但实现不同的函数，以及 `excluded` 目录中的副本。运行下面的命令可生成示例报告并排除该目录：

```sh
uv run atlas duplicates examples/duplicate_blocks --exclude excluded --html /tmp/duplicates.html
```

打开 `/tmp/duplicates.html`，逐组对照片段、路径、行号和源码。可使用 `--min-tokens N` 调整最小片段长度，也可重复指定 `--exclude DIR` 排除多个目录。

## 浏览架构图

`scan` 会根据已解析的导入和跨模块静态调用生成按包聚类的依赖图。点击浏览器中的包可展开子包，再点击模块即可高亮依赖并查看索引到的符号源码。扫描结果也包含 Mermaid、SVG 和独立 HTML 图表。

可以使用仓库附带的示例项目体验从扫描到导出架构图的流程：

```sh
uv run atlas scan examples/architecture_demo --out /tmp/atlas-architecture-demo
uv run atlas diagram /tmp/atlas-architecture-demo --format html
```

打开 `/tmp/atlas-architecture-demo/architecture.html`，点击 `atlas_shop.api`，再在源码查看器中选择 `checkout`，即可查看 `api.py:4` 附近的源码。扫描结果还包含 `architecture.svg` 和 `architecture.mmd`。也可以按包筛选并导出其他图表：

```sh
uv run atlas diagram /tmp/atlas-architecture-demo --package atlas_shop.domain --format svg --out /tmp/domain.svg
uv run atlas diagram /tmp/atlas-architecture-demo --format mermaid --out /tmp/architecture.mmd
```

## 浏览 Git 历史

创建一个包含三次提交的本地 Git 仓库，然后索引并启动浏览器：

```sh
sh examples/history_fixture/setup_git.sh
uv run atlas scan examples/history_fixture/repository --out examples/history_fixture/repository/.atlas
uv run atlas serve examples/history_fixture/repository/.atlas
```

在浏览器中搜索 `price_for` 并选择该符号。历史面板会链接到相关提交、列出同一提交修改的其他文件，并显示本地差异。代码归属面板会将选中行对应到提交。选择某个提交可查看其文件列表和差异。

也可以在终端中查看符号提交记录、第 8 行的代码归属和最新提交差异：

```sh
uv run atlas history symbol price_for --repo examples/history_fixture/repository --atlas examples/history_fixture/repository/.atlas
uv run atlas history blame src/catalog.py --repo examples/history_fixture/repository --line 8
uv run atlas history commit HEAD --repo examples/history_fixture/repository
```

任一 history 命令都可以添加 `--json` 输出机器可读结果。每个示例目录只需运行一次初始化脚本。若要重新创建历史记录，删除生成的 `repository` 目录后再次运行脚本。

## 查找 HTTP 路由

`atlas routes` 会扫描 Python 项目，并在终端列出 HTTP 方法、有效路径、框架、处理函数、源码行和字面路由前缀。可添加 `--json` 或 `--format markdown` 更换输出格式。在浏览器的 Endpoints 页面中，可按方法或路径筛选，再选择处理函数跳转到源码。

Atlas 通过分析 Python 语法读取路由声明，不会导入应用程序。FastAPI 支持 `@app.get(...)`、`@router.get(...)`、`api_route(..., methods=[...])`、带前缀的 `APIRouter` 和字面量 `include_router(..., prefix=...)`。Flask 支持 `@app.route(...)`、`@blueprint.route(...)` 及常见 HTTP 方法装饰器。蓝图可使用 `url_prefix`，并可在注册时指定字面前缀。动态路径或前缀会显示为未解析并附带源码表达式，Atlas 不会执行代码来猜测其值。

`examples/http_routes/` 中包含带 FastAPI 路由器前缀和 Flask 蓝图前缀的应用。下面的冒烟脚本会启动两个应用、发送示例请求、使用 `atlas` 命令索引路由并启动浏览器界面。结束时按 Ctrl+C 停止服务：

```sh
UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv" uv sync --dev
"${TMPDIR:-/tmp}/venv/bin/pip" install fastapi uvicorn flask
PATH="${TMPDIR:-/tmp}/venv/bin:$PATH" python3 scripts/smoke-http-routes.py
```

也可以直接检查示例应用，或创建索引供后续浏览：

```sh
UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv" uv run atlas routes examples/http_routes/fastapi_app
UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv" uv run atlas routes examples/http_routes/flask_app --format markdown
UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv" uv run atlas scan examples/http_routes --out /tmp/atlas-http-routes
UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv" uv run atlas serve /tmp/atlas-http-routes
```

## 生成 FastAPI 请求目录

`api-catalog` 会静态分析 FastAPI 路由声明和参数默认值，按路由分组输出接口目录，并生成包含 curl 示例的 HTML 报告。动态路径和未知字段会明确标记，方便补充。分析过程不会导入或运行应用程序。

在一个终端中启动附带的 FastAPI 示例应用。请先将 FastAPI 和 Uvicorn 安装到临时环境：

```sh
python3 -m venv "${TMPDIR:-/tmp}/venv"
"${TMPDIR:-/tmp}/venv/bin/pip" install fastapi uvicorn
PYTHONPATH=examples "${TMPDIR:-/tmp}/venv/bin/uvicorn" api_catalog.main:app --host 127.0.0.1 --port 8103
```

在另一个终端生成请求目录，再从 HTML 报告中复制 curl 示例访问运行中的应用：

```sh
uv run atlas api-catalog --root examples/api_catalog --base-url http://127.0.0.1:8103
```

报告默认写入 `examples/api_catalog/api-catalog.html`。可通过 `--html /tmp/api-catalog.html` 指定其他位置。

## 浏览数据库模型

`database-map` 会静态读取明确声明的 SQLAlchemy 和 Django 模型，不会导入应用代码或连接数据库。报告包含数据表、字段、主键、外键、可空属性和已识别的关系目标。动态或无法解析的目标会单独标记。`scan` 也会将模型图加入浏览器界面，方便搜索实体并跳转到源码定义。

附带的示例包括 SQLAlchemy 项目和 Django 应用，可使用以下命令查看 JSON、Mermaid、HTML 输出，并生成浏览器索引：

```sh
atlas database-map examples/database_map/sqlalchemy --format json --out .atlas/sqlalchemy-map.json
atlas database-map examples/database_map/sqlalchemy --format mermaid --out .atlas/sqlalchemy-map.mmd
atlas database-map examples/database_map/django_project --format html --out .atlas/django-map.html
atlas scan examples/database_map/sqlalchemy --out .atlas/sqlalchemy
atlas serve .atlas/sqlalchemy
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

浏览器界面只在运行它的本机提供服务。生成的索引包含用于源码导航的代码片段，因此处理私有仓库时应妥善保管输出目录。

## 审查拉取请求

`review` 会比较两个已提交的 Git 树，并根据调用方、导入方、公共入口和邻近测试文件为变更的 Python 符号评估审查风险。它直接读取两个版本，因此可在当前检出状态下比较分支、标签或提交 ID。已删除符号会使用基准版本中的调用方和源码位置。

试用示例商店项目前，先创建本地 Git 分支，再查看 Atlas 将分析的差异：

```sh
sh examples/sample-project/setup_git.sh
git -C examples/sample-project diff --stat main feature
uv run atlas review --repo examples/sample-project --base main --head feature --html /tmp/review.html
```

打开 `/tmp/review.html`，在变更文件列表中选择 `checkout`，再沿 `sample_shop.api.place_order` 找到调用位置。Atlas 也会列出相关测试 `tests/test_checkout.py`。邻近测试是依据文件命名或调用关系提供的审查线索。命令会在终端打印审查清单。添加 `--markdown /tmp/review.md` 可同时保存适合放入拉取请求的 Markdown 副本。

## 开发

```sh
uv sync --dev
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv build
```
