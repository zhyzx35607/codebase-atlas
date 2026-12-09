# 无调用者函数候选示例

这个原创小项目用于演示静态调用关系扫描。`sample_service.worker.normalize_name` 被项目中的其他函数调用，因此不应出现在无调用者候选中；`sample_service.orphan.legacy_cache_key` 没有项目内调用点；`sample_service.public_api.plugin_hook` 和公开类 `PluginExtension` 的 `handle_event` 方法也没有内部调用点，但都通过 `__all__` 暴露，应优先人工审阅。

“未发现调用者”表示扫描范围内没有找到可静态确认的调用边，不代表函数可以删除。反射、动态调用、插件加载和项目外消费者都可能使用一个函数。

从仓库根目录安装开发版本并运行真实 CLI 冒烟脚本：

```sh
export UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv"
uv sync --dev
UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/venv" uv run python examples/dead_code_candidates/smoke.py
```

手动生成 HTML 浏览页和 CSV 清单：

```sh
uv run atlas dead-code-candidates examples/dead_code_candidates/project \
  --html /tmp/dead-code-candidates.html \
  --csv /tmp/dead-code-candidates.csv
```

HTML 报告包含符号文件、定义行号和源码跳转；CSV 可用于后续审阅与规划。示例源码位于 `project/sample_service/`。
