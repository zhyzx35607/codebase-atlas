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
