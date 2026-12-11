# 待办清单：repository-requests

共 **1** 项。源码位置使用项目相对路径，行号从 1 开始。

- [ ] ` TODO ` [src/requests/adapters.py:663](src/requests/adapters.py#L663) — ` # TODO: Remove this in 3.0.0: see #2811 `

  ```text
   661           except MaxRetryError as e:
   662               if isinstance(e.reason, ConnectTimeoutError):
   663 →                 # TODO: Remove this in 3.0.0: see #2811
   664                   if not isinstance(e.reason, NewConnectionError):
   665                       raise ConnectTimeout(e, request=request)
  ```
