# Git 暂存审查示例

`shop/checkout.py` 导入并调用 `shop/pricing.py` 中的折扣函数。以下命令创建一个临时 Git 仓库并暂存折扣比例的修改，随后仅在工作区继续编辑折扣函数和结账模块。

先安装 Atlas，然后在 Atlas 源码仓库根目录运行以下命令。使用 uv 时，可以用 `uv run atlas` 代替 `atlas`。测试仓库和导出的 Markdown 都保存在系统临时目录中。[安装与快速开始](../../README.md#安装与快速开始)

```sh
review_home=$(mktemp -d "${TMPDIR:-/tmp}/atlas-staged-review.XXXXXX")
review_repo="$review_home/repository"
git init -q --template= "$review_repo"
cp -R examples/staged_review/project/. "$review_repo/"
git -C "$review_repo" add -- shop
git -C "$review_repo" -c user.name='Atlas 示例' \
  -c user.email=atlas@example.invalid -c commit.gpgsign=false commit -qm '建立商店示例'

cat > "$review_repo/shop/pricing.py" <<'PY'
def calculate_discount(amount: int) -> int:
    return amount // 10
PY
git -C "$review_repo" add -- shop/pricing.py

cat > "$review_repo/shop/pricing.py" <<'PY'
def calculate_discount(amount: int) -> int:
    return amount // 5
PY
{
  printf '# 仅在工作区添加的备注\n\n'
  git -C "$review_repo" show :shop/checkout.py
} > "$review_repo/shop/checkout.py"

atlas working-tree-impact --repo "$review_repo" --scope staged \
  --output "$review_home/review.md"
```

终端输出摘录

```text
暂存文件审查导航
暂存文件（1）
- shop/pricing.py（M）
  模块 shop.pricing
  分析范围 检查 Git index 快照中可静态解析的直接模块引用。
  直接引用模块（静态，1）
    shop.checkout（shop/checkout.py:1）
      from shop.pricing import calculate_discount
```

`git show :路径` 读取暂存源码，可用来对照报告里的路径和行号。

```sh
cat "$review_home/review.md"
git -C "$review_repo" show :shop/checkout.py | nl -ba
nl -ba "$review_repo/shop/checkout.py"
git -C "$review_repo" show :shop/pricing.py
cat "$review_repo/shop/pricing.py"
```

导出的 Markdown 摘录

````markdown
# 暂存文件审查导航

## [ ] `shop/pricing.py`（M）

模块 `shop.pricing`

分析范围 检查 Git index 快照中可静态解析的直接模块引用。

### 直接引用模块（静态，1）

- [ ] `shop.checkout`（`shop/checkout.py:1`）

```python
from shop.pricing import calculate_discount
```
````

导入语句在 `shop/checkout.py` 的暂存快照中位于第 1 行，在工作区位于第 3 行。暂存的折扣计算是 `amount // 10`，工作区中的版本是 `amount // 5`。
