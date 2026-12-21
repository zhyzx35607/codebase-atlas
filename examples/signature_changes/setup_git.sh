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
if [ -n "$(find "$repo_dir" -mindepth 1 -maxdepth 1 -print -quit)" ]; then
    printf '目标目录不为空：%s\n' "$repo_dir" >&2
    exit 1
fi

git -C "$repo_dir" init --quiet -b main
git -C "$repo_dir" config user.name "Atlas 示例作者"
git -C "$repo_dir" config user.email "atlas-fixture"

install_revision() {
    revision=$1
    message=$2
    rm -rf "$repo_dir/src"
    cp -R "$fixture_dir/revisions/$revision/src" "$repo_dir/"
    git -C "$repo_dir" add src
    git -C "$repo_dir" commit --quiet -m "$message"
    git -C "$repo_dir" tag "$revision"
}

install_revision v1.0.0 "feat: 发布订单查询基础接口"
install_revision v1.1.0 "feat: 扩展订单查询和金额计算签名"

cp "$fixture_dir/working_tree/src/signature_release/api.py" \
    "$repo_dir/src/signature_release/api.py"

printf '已创建示例 Git 仓库：%s\n' "$repo_dir"
printf '已创建标签：v1.0.0、v1.1.0\n'
printf '已留下未暂存修改：src/signature_release/api.py\n'
