#!/bin/sh
set -eu

fixture_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repo_dir=${1:-"$fixture_dir/repository"}
mkdir -p "$repo_dir"
repo_dir=$(CDPATH= cd -- "$repo_dir" && pwd)

if [ -e "$repo_dir/.git" ]; then
    printf '示例 Git 仓库已存在：%s\n' "$repo_dir" >&2
    printf '请先删除该目录，再重新创建示例历史。\n' >&2
    exit 1
fi

git -C "$repo_dir" init --quiet -b main
git -C "$repo_dir" config user.name "Atlas 示例作者"
git -C "$repo_dir" config user.email "atlas-fixture"

commit_revision() {
    revision=$1
    message=$2
    mkdir -p "$repo_dir/src"
    cp "$fixture_dir/revisions/$revision/src/catalog.py" "$repo_dir/src/catalog.py"
    git -C "$repo_dir" add src/catalog.py
    git -C "$repo_dir" commit --quiet -m "$message"
    git -C "$repo_dir" tag "$revision"
}

commit_revision v1 "feat: 建立商品查询与旧版购物车接口"
commit_revision v2 "feat: 新增税额估算接口"
commit_revision v3 "feat: 调整商品查询签名并更新报价接口"

printf '已创建示例 Git 仓库：%s\n' "$repo_dir"
printf '比较版本：v1..v3（中间版本：v2）\n'
