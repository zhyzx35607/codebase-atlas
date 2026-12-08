# Codebase Atlas

Codebase Atlas 是一款在本机运行的 Python 代码浏览工具。它会为项目建立可点击的代码索引，帮助你查找模块、类、函数、导入关系、可静态解析的引用，以及 FastAPI 和 Flask 路由；你可以在浏览器中搜索符号、查看源码、浏览依赖并追踪可能受影响的代码。

索引通过 Python AST 生成，保存在指定的本地目录中。项目源码不会上传。

## 安装与快速开始

需要 Python 3.10 或更新版本，并安装 [uv](https://docs.astral.sh/uv/)。在本仓库中安装依赖，为任意 Python 项目建立索引并启动本地浏览器：

```sh
uv sync
uv run atlas scan ./project --out .atlas
uv run atlas serve .atlas
```

打开 `serve` 打印的本地地址，搜索函数或路由并选择结果即可查看源码。依赖和影响分析会显示直接导入者与已解析的调用者；无法静态确认的引用会单独标注。

## 查看函数调用关系

`symbol-calls` 可从函数名或文件位置开始，列出它的直接调用者和它直接调用的函数。查询范围包括同一文件中的函数，以及通过明确导入关系可确认的项目内函数；报告展示调用文件和行号，并提供可展开的两层调用关系。点击调用边可查看实际调用语句，点击函数节点可跳回源码。

```sh
uv run atlas symbol-calls examples/symbol_calls/project --symbol sample_app.billing.calculate_total
uv run atlas symbol-calls examples/symbol_calls/project --symbol sample_app.billing.calculate_total --format html --out /tmp/calculate-total-calls.html
```

查询文件位置时使用 `--file` 和 `--line` 指定目标定义所在行，也可用 `--direction incoming|outgoing|both` 选择调用方向，或用 `--format text|json|html` 选择输出格式。动态调用、复杂方法派发以及存在歧义的同名函数会标记为未解析，不会猜测目标。递归调用会作为边显示，展开报告不会无限递归。示例项目与真实 CLI 冒烟脚本位于 `examples/symbol_calls/`：

```sh
python examples/symbol_calls/smoke.py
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

## 浏览 Git 历史

创建一个含三次提交的本地 Git 仓库，然后为它建立索引并启动浏览器：

```sh
sh examples/history_fixture/setup_git.sh
uv run atlas scan examples/history_fixture/repository --out examples/history_fixture/repository/.atlas
uv run atlas serve examples/history_fixture/repository/.atlas
```

在浏览器中搜索 `price_for` 并选择它。历史面板会链接到每次提交，列出该提交中其他变更文件并显示本地差异；归属面板会标明选中源码行对应的提交。选择一条提交还可以查看它的变更文件列表和差异。

也可以在终端查看符号提交记录、第 8 行的代码归属以及最新提交的差异：

```sh
uv run atlas history symbol price_for --repo examples/history_fixture/repository --atlas examples/history_fixture/repository/.atlas
uv run atlas history blame src/catalog.py --repo examples/history_fixture/repository --line 8
uv run atlas history commit HEAD --repo examples/history_fixture/repository
```

任一历史命令都可添加 `--json` 输出机器可读的数据。每个示例目录只需运行一次初始化脚本；如需重建历史，先删除生成的 `repository` 目录，再重新运行脚本。

## 查看 HTTP 路由

`atlas routes` 只读取 Python 源码的语法树，不会导入应用或启动服务。首版识别 FastAPI 与 `APIRouter` 的 `get`、`post`、`put`、`delete`、`patch`、`options`、`head`、`trace`、`api_route` 装饰器，支持字面量路径、标签，以及可静态解析的嵌套 `include_router` 前缀。动态路径、未解析的别名或挂载会列在“待确认”中，不会推测地址。

在终端查看接口，或生成可离线搜索和浏览源码的单文件 HTML：

```sh
uv run atlas routes examples/route_map
uv run atlas routes examples/route_map --format json
uv run atlas routes examples/route_map --search orders --method GET
uv run atlas routes examples/route_map --group orders --html .atlas/routes.html
```

HTML 按路径、方法、分组、标签和处理函数筛选；点击源码位置会在报告内打开完整源文件并定位到处理函数定义行。完整的多文件示例与真实服务核对脚本位于 [examples/route_map](examples/route_map/README.md)。准备好 FastAPI 与 Uvicorn 后，可运行 `python examples/route_map/smoke.py`，将扫描结果与示例服务的 OpenAPI 比较。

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

请求由 `fastapi_example.main.get_item` 处理，它会调用 `fastapi_example.catalog.lookup_item`。在浏览器的“路由”视图中搜索 `/api/items/{item_id}` 并选择 `get_item`，即可查看其源码；选择本地调用列表中的 `lookup_item` 可打开辅助函数。

`review` 会比较两个已提交的 Git 树，并根据调用方、导入方、公共入口和邻近测试文件为变更的 Python 符号评估审查风险。它直接读取两个版本，因此可在当前检出状态下比较分支、标签或提交 ID。已删除符号会使用基准版本中的调用方和源码位置。

Flask 项目仍可通过 `atlas scan` 查看已有的浏览器路由视图；独立的 `atlas routes` 接口地图聚焦于 FastAPI。

随后请求并浏览端点：

```sh
curl -i http://127.0.0.1:8102/api/items/42
uv run atlas scan examples/flask_example --out .atlas
uv run atlas serve .atlas
```

Flask 请求由 `flask_example.app.get_item` 处理，并调用 `flask_example.catalog.lookup_item`；蓝图注册会添加 `/api` 前缀。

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

## 审查拉取请求

`review` 会比较两个已提交的 Git 树，并依据变更符号的调用者、导入者、公开入口和附近测试对审查风险排序。它直接读取两个版本，因此可在当前工作区中比较任意分支、标签或提交。已删除符号的分析会使用基准版本中的调用者和源码位置。

试用示例商店：创建本地示例分支，并查看 Atlas 将分析的差异：

```sh
sh examples/sample-project/setup_git.sh
git -C examples/sample-project diff --stat main feature
uv run atlas review --repo examples/sample-project --base main --head feature --html /tmp/review.html
```

打开 `/tmp/review.html`，在“变更文件”中选择 `checkout`，再沿 `sample_shop.api.place_order` 跳转到调用它的代码行。Atlas 还会列出附近测试 `tests/test_checkout.py`。附近测试是根据文件命名或调用关系找到的审查线索。命令也会在终端打印审查清单；添加 `--markdown /tmp/review.md` 可将清单保存为 Markdown 文件，便于附在拉取请求中。

## 开发

```sh
uv sync --dev
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv build
```
