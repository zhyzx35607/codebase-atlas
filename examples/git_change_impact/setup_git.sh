#!/bin/sh
set -eu

fixture_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repo_dir=${1:-"$fixture_dir/repository"}
mkdir -p "$repo_dir"
repo_dir=$(CDPATH= cd -- "$repo_dir" && pwd)

if [ -e "$repo_dir/.git" ]; then
    printf '示例 Git 仓库已存在：%s\n' "$repo_dir" >&2
    printf '请先删除该目录，再重新创建示例工作区。\n' >&2
    exit 1
fi

git -C "$repo_dir" init --quiet -b main
git -C "$repo_dir" config user.name "Atlas 示例作者"
git -C "$repo_dir" config user.email "atlas-fixture@example.invalid"
cp -R "$fixture_dir/base/." "$repo_dir/"
git -C "$repo_dir" add .
git -C "$repo_dir" -c commit.gpgsign=false commit --quiet -m "建立 Python 与 Rust 示例模块"
cp -R "$fixture_dir/working_tree/." "$repo_dir/"

printf '已创建示例 Git 仓库：%s\n' "$repo_dir"
printf '基准：HEAD；当前工作区包含 Python、Rust 和无关说明文件改动。\n'
