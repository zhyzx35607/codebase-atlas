#!/bin/sh
set -eu

fixture_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repo_dir=${1:-"$fixture_dir/repository"}
mkdir -p "$repo_dir"
repo_dir=$(CDPATH= cd -- "$repo_dir" && pwd)

if [ -e "$repo_dir/.git" ]; then
    printf 'Git 仓库已存在：%s\n' "$repo_dir" >&2
    printf '请使用另一个目录，或先删除该示例仓库。\n' >&2
    exit 1
fi
if [ -n "$(find "$repo_dir" -mindepth 1 -maxdepth 1 -print -quit)" ]; then
    printf '目标目录不为空：%s\n' "$repo_dir" >&2
    exit 1
fi

git -C "$repo_dir" init --quiet --initial-branch=main
git -C "$repo_dir" config user.name "Atlas 示例"
git -C "$repo_dir" config user.email "atlas-fixture"
cp -R "$fixture_dir/revisions/main/." "$repo_dir/"
git -C "$repo_dir" add src rust_project
git -C "$repo_dir" commit --quiet -m "feat: 新增折扣计算与结账调用"

git -C "$repo_dir" switch --quiet --create feature
cp "$fixture_dir/revisions/feature/src/shop/pricing.py" "$repo_dir/src/shop/pricing.py"
cp "$fixture_dir/revisions/feature/rust_project/src/pricing.rs" \
    "$repo_dir/rust_project/src/pricing.rs"
git -C "$repo_dir" add src/shop/pricing.py rust_project/src/pricing.rs
git -C "$repo_dir" commit --quiet -m "fix: 调整商品折扣比例"

printf '已创建示例 Git 仓库：%s\n' "$repo_dir"
