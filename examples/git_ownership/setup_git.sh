#!/bin/sh
set -eu

fixture_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repo_dir="$fixture_dir/repository"

if [ -e "$repo_dir/.git" ]; then
    printf '示例 Git 仓库已存在：%s\n' "$repo_dir" >&2
    printf '请先删除 repository/，再重新创建历史。\n' >&2
    exit 1
fi

mkdir -p "$repo_dir"
git -C "$repo_dir" init --quiet -b main

commit_as() {
    name=$1
    date=$2
    message=$3
    git -C "$repo_dir" add src
    GIT_AUTHOR_NAME="$name" GIT_AUTHOR_EMAIL=atlas-fixture \
        GIT_COMMITTER_NAME="$name" GIT_COMMITTER_EMAIL=atlas-fixture \
        GIT_AUTHOR_DATE="$date" GIT_COMMITTER_DATE="$date" \
        git -C "$repo_dir" commit --quiet -m "$message"
}

mkdir -p "$repo_dir/src/catalog" "$repo_dir/src/payments"
cp "$fixture_dir/revisions/v1/src/catalog/products.py" "$repo_dir/src/catalog/"
commit_as "林岚" "2026-04-12T09:30:00+08:00" "feat: 新增商品目录查询"

cp "$fixture_dir/revisions/v2/src/catalog/pricing.py" "$repo_dir/src/catalog/"
cp "$fixture_dir/revisions/v2/src/payments/checkout.py" "$repo_dir/src/payments/"
commit_as "周航" "2026-05-08T14:15:00+08:00" "feat: 增加商品定价与订单结账"

cp "$fixture_dir/revisions/v3/src/payments/checkout.py" "$repo_dir/src/payments/"
cp "$fixture_dir/revisions/v3/src/payments/refunds.py" "$repo_dir/src/payments/"
commit_as "陈澄" "2026-06-21T10:45:00+08:00" "feat: 支持付款确认和退款申请"

printf '已创建示例 Git 仓库：%s\n' "$repo_dir"
