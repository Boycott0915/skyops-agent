# 核心 Bad Case 与修复记录

这些案例均来自实际实现/测试，不是面试题式虚构。

| Bad Case | 根因 | 修复 | 回归证据 |
|---|---|---|---|
| MCP 额外参数被函数签名模型丢弃 | 只依赖 FastMCP 自动 Schema 不够 | `StrictTool.run()` 在函数调用前校验原始 dict | `test_schema_violation_is_tool_error` |
| MCP 测试退出时残留 SSE 后台写入 | 传输/响应模式不适合无状态工具测试 | `json_response=True + stateless_http=True`，仍为 Streamable HTTP | 15 个真实协议测试与 smoke 干净退出 |
| AnyIO cancel-scope 跨任务错误 | async-generator fixture 与测试任务生命周期交叉 | 每个测试函数自行进入/退出 ClientSession | `test_mcp_protocol.py` |
| 新版 MCP Client 参数不兼容 | 旧调用方式未注入自定义 HTTP Client | `streamable_http_client(http_client=...)` | `test_otel_mcp.py` |
| 无 Token 测试异常类型判断错误 | SDK 将 HTTP 401 包装在 ExceptionGroup | 检查叶节点 `httpx.HTTPStatusError.response.status_code` | `test_mcp_auth.py` |
| 已认证用户越权调用工具 | 传输层只证明身份，不知道每个工具权限 | 注册表声明 Scope，`StrictTool` 统一检查 | Reviewer 调 `asset.get` 被拒绝 |
| 同幂等键并发创建仍可能冲突 | 唯一键错误可能在 autoflush 提前抛出 | `IntegrityError` 处理覆盖整个创建事务 | Step 9 并发评测场景 |
| 全新评测器鉴权配置串用 | `get_settings()` 有缓存 | 测试切换配置时显式清缓存 | `eval/run.py` 11/11 场景 |
| Neo4j/pgvector 关闭时事件循环已关闭 | 驱动在另一个 `asyncio.run()` 中释放 | 在同一个 async 生命周期 `finally` 中关闭 | `test_graph_stores.py` |
| asyncpg 插入 JSONB 报 dict.encode | driver 不自动序列化 dict | 显式 `json.dumps(metadata)` | pgvector 真实容器测试 |
| 图融合结果反而低于图单独检索 | RRF 会稀释强图路径证据 | 保留负结果，不宣称融合必然更好 | `docs/reports/graphrag-eval.json` |
| 旧航线遇到新增禁飞区仍显示有效 | 用“能重新规划”替代“当前路径有效” | 直接检查现有航段与最新 Polygon 相交 | `test_dynamic_geofence_invalidates_existing_plan` |

## 通用经验

1. 先确定不变量，再写实现；例如“同一 Grant 只能消费一次”。
2. 协议测试必须走真实网络，进程内函数成功不能证明 MCP 互操作。
3. 生命周期和权限属于主路径，不是最后补的异常分支。
4. 测试发现设计问题时优先简化，不通过增加隐藏状态绕过。
5. 负结果同样进入报告，避免为了简历数字调参。
