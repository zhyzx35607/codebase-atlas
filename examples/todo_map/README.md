# TODO 清单示例

`sample_app/` 是一个小型商店示例，包含折扣计算、库存展示和第三方库存同步。注释中混有 `TODO`、`FIXME` 与团队自定义的 `UX`、`LATER` 标记，适合验证按类别扫描和源码定位。

从仓库根目录运行：

```sh
uv run atlas todo-map examples/todo_map/sample_app
uv run atlas todo-map examples/todo_map/sample_app --marker UX --marker LATER --html /tmp/todo-map.html
```

第一条命令列出默认的 `TODO` 和 `FIXME` 项。第二条命令把团队标记加入扫描，并生成可离线打开的 HTML 清单。HTML 中点击文件与行号即可跳转到报告内嵌的源码位置。
