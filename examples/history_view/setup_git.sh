#!/bin/sh
set -eu

fixture_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repo_dir=${1:-"$fixture_dir/repository"}
repo_dir=$(mkdir -p "$repo_dir" && CDPATH= cd -- "$repo_dir" && pwd)

if [ -e "$repo_dir/.git" ]; then
    printf 'Git 仓库已存在：%s\n' "$repo_dir" >&2
    printf '请先删除该示例目录，再重新创建历史。\n' >&2
    exit 1
fi

mkdir -p "$repo_dir/src"
git -C "$repo_dir" init --quiet -b main
git -C "$repo_dir" config user.name "Atlas 示例"
git -C "$repo_dir" config user.email "atlas-fixture"

cp "$fixture_dir/revisions/v1/catalog.py" "$repo_dir/src/catalog.py"
git -C "$repo_dir" add src/catalog.py
git -C "$repo_dir" commit --quiet -m "feat: 新增商品价格查询"

cp "$fixture_dir/revisions/v2/catalog.py" "$repo_dir/src/catalog.py"
cp "$fixture_dir/revisions/v2/pricing.py" "$repo_dir/src/pricing.py"
git -C "$repo_dir" add src/catalog.py src/pricing.py
git -C "$repo_dir" commit --quiet -m "feat: 支持批量折扣计算"

cp "$fixture_dir/revisions/v3/catalog.py" "$repo_dir/src/catalog.py"
cp "$fixture_dir/revisions/v3/pricing.py" "$repo_dir/src/pricing.py"
git -C "$repo_dir" add src/catalog.py src/pricing.py
git -C "$repo_dir" commit --quiet -m "fix: 校验购买数量并调整折扣"

printf '已创建示例 Git 仓库：%s\n' "$repo_dir"
