# Python 函数与方法签名差异示例

这个示例生成一个独立的本地 Git 仓库，包含 `v1.0.0` 和 `v1.1.0` 两个提交及标签。创建标签后，脚本还会直接修改 `src/signature_release/api.py`，留下一个未暂存的 `channel` 参数变化。

在 Atlas 源码仓库根目录运行：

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

状态应显示未暂存修改：

```text
 M src/signature_release/api.py
```

## 预期报告

`v1.0.0` 与 `v1.1.0` 的差异报告应包含：

| 符号 | 变化 |
| --- | --- |
| `signature_release.api.get_order` | 增加仅限关键字参数 `include_archived` |
| `signature_release.api.Order.total` | 增加可选参数 `discount_cents` |

`body_only` 在两个提交中的签名一致，只变化了函数体，因此不会出现在报告中。未暂存的 `channel` 参数也不会出现在报告中，因为 `signature-diff` 只读取两个 Git ref 对应的提交树，不读取暂存区或当前工作区。

## 范围与限制

`signature-diff` 用于比较指定 Git ref 中的公开 Python 函数和方法签名，可通过重复 `--path` 参数限定仓库相对文件或目录。默认输出终端格式，也支持 Markdown 和 JSON；报告包含版本签名与源码位置。静态签名报告仅描述源码声明，不证明运行时兼容性，也不判断实现行为、参数语义或真实调用方是否受影响。

若希望将本地修改纳入比较，应先将它记录为一个可解析的 Git 提交或标签，再把该 ref 作为比较端点。完整命令参数见项目根目录的公开签名比较说明。
