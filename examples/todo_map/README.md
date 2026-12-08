# TODO 清单示例

`sample_app/` 是一个可独立扫描的小型商店示例，包含折扣结账、库存补货、库存展示和第三方库存同步。源码中的待办注释混有默认的 `TODO`、`FIXME` 与团队自定义的 `UX`、`LATER` 标记，适合验证跨文件汇总、按类别筛选和源码定位。

从仓库根目录运行：

```sh
uv run atlas todo-map examples/todo_map/sample_app
uv run atlas todo-map examples/todo_map/sample_app --marker UX --marker LATER --html /tmp/todo-map.html
```

第一条命令列出默认的 `TODO` 和 `FIXME` 项，当前示例共 5 项。第二条命令保留这两类默认标记、追加团队标记，并生成可离线打开的 HTML 清单；当前共 7 项。HTML 中点击文件与行号即可展开对应文件，并跳转到报告内嵌的源码行，无需启动服务或联网。
