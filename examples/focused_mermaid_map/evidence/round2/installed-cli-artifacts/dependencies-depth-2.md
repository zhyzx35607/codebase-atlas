# 聚焦模块静态依赖图

- 中心模块：`app.center`
- 源码位置：`app/center.py:1`
- 展开方向：`dependencies`（依赖项）
- 最大层数：2
- 范围：6 个模块，6 条静态模块依赖关系

箭头始终表示“依赖方 → 被依赖方”；查找依赖方时也保持原始依赖方向。

## Mermaid 图

```mermaid
flowchart LR
  subgraph c0["app"]
    n1["app.branch"]
    n2["app.center"]
    n3["app.cycle_a"]
    n4["app.cycle_b"]
    n7["app.middle"]
  end
  subgraph c1["app.one"]
    n9["app.one.common"]
  end
  n1 --> n7
  n2 --> n1
  n2 --> n3
  n2 --> n9
  n3 --> n4
  n4 --> n3
```

## 模块与源码路径

| 模块 | 源码位置 | 距中心层数 |
| --- | --- | --- |
| `app.branch` | `app/branch.py:1` | 1 |
| `app.center` | `app/center.py:1` | 0 |
| `app.cycle_a` | `app/cycle_a.py:1` | 1 |
| `app.cycle_b` | `app/cycle_b.py:1` | 2 |
| `app.middle` | `app/middle.py:1` | 2 |
| `app.one.common` | `app/one/common.py:1` | 1 |

## 路径清单

每个可达模块展示一条最短静态路径；箭头仍表示原始依赖方向。

- `app/center.py:1` → `app/branch.py:1`
- `app/center.py:1` → `app/cycle_a.py:1`
- `app/center.py:1` → `app/one/common.py:1`
- `app/center.py:1` → `app/cycle_a.py:1` → `app/cycle_b.py:1`
- `app/center.py:1` → `app/branch.py:1` → `app/middle.py:1`

## 静态分析边界

- 仅使用已有索引内已解析的 Python/Rust 项目内导入、调用或引用关系；不重新扫描源码。
- 范围包含所选节点之间的全部静态关系，包括环和跨分支关系；层数按所选方向的最短模块距离计算。
- 这不是完整运行时调用图，也不表示实际执行顺序或运行时行为保证。
- 动态导入、反射、插件发现、配置驱动加载、生成代码，以及未解析、启发式或外部依赖可能缺失。
- 索引可能陈旧；需要反映源码变更时，请先重新扫描。
