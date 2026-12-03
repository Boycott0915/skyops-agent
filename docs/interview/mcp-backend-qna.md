# MCP / Agent 后端面试问答

## 1. 这个项目的 MCP 主线是什么？

一条可复用工程链：非密配置组 → FastMCP Streamable HTTP Server → 显式工具注册 → 原始参数严格校验 → OIDC/Scope → 配置化 Client 生命周期 → OTel → 真实协议测试。设备、工单和航线只是工具样例。

## 2. 为什么使用官方 SDK，而不是手写 JSON-RPC？

官方 SDK 已处理协议版本、能力协商、Streamable HTTP、会话、标准错误和鉴权中间件。手写协议会把大量精力花在 framing/session 边界上，也更容易与真实 Client 不兼容。本项目只保留工具治理这一层自定义逻辑。

## 3. Streamable HTTP 与 SSE 是什么关系？

Streamable HTTP 是当前使用的 MCP 传输；Server 可以选择 JSON 响应或流式响应。本项目 `json_response=True + stateless_http=True`，仍是 Streamable HTTP，不是退回旧 SSE transport。它更适合无状态工具调用，也避免测试退出时残留 SSE writer。

## 4. 已经有 Pydantic 函数签名，为什么还重写 StrictTool.run？

因为函数签名模型可能在校验业务函数前丢弃额外字段。`StrictTool` 对原始 arguments 执行 `extra="forbid"` 的 Model 校验，确保未知字段不会被静默接受，再进入 Scope 和函数调用。

## 5. 工具注册表解决了什么？

把函数、名称、描述、输入 Model 和 Scope 集中声明，避免每个工具复制鉴权/Schema 代码；配置白名单可以在注册阶段裁剪工具。新增工具只需增加注册项和测试。

## 6. Client/Server 生命周期如何验证？

真实 Uvicorn 启动 ASGI App，官方 Client 依次 initialize、tools/list、tools/call；HTTP Client、transport streams、ClientSession 在同一个 async context 中关闭。测试最后断言 Uvicorn 线程退出，smoke 也验证进程能正常停止。

## 7. 为什么需要两层权限？

Bearer/OIDC 解决“你是谁”，工具 Scope 解决“你能否调用这个工具”，Grant 解决“这一次具体写入是否被批准”。因此合法 Reviewer 可以初始化，却不能调用 `asset.get`；Inspector 有 `mission:write` 仍可能因 Grant 不存在而失败。

## 8. 无 Token 和 Scope 不足分别怎么表现？

无有效 Token 在 HTTP 鉴权中间件返回 401；合法 Token 进入 `tools/call` 后，缺少工具 Scope 返回工具错误 `insufficient_scope`。测试按真实 SDK 的 ExceptionGroup/HTTPStatusError 结构验证 401。

## 9. OIDC 如何接入 MCP？

实现官方 `TokenVerifier.verify_token()`，内部复用 RS256、issuer、audience、exp/iat/sub 校验，并返回 `AccessToken(client_id, scopes, subject, claims)`。FastMCP 通过 `AuthSettings` 启用 Resource Server 中间件。

## 10. Grant 为什么不能只放在内存里？

进程重启会丢失，多 Worker 也无法一致消费。PostgreSQL Grant 绑定 intent digest、mission、有效期和状态，通过行锁/唯一约束保证一次消费；改参、过期、跨任务和重放均失败关闭。

## 11. 幂等键和 Outbox 分别解决什么？

幂等键防止同一请求重试制造多个业务事实；Outbox 解决数据库提交与外部副作用之间没有原子性的问题。租约允许 Worker 恢复，Fence 防止过期 Worker 继续写，ACK 保证可重复投递不会重复生效。

## 12. LangGraph Checkpointer 能替代业务数据库吗？

不能。Checkpointer 保存图状态和中断恢复点，不应成为审批、Grant、工单或 Outbox 的唯一事实源。恢复图时必须查询权威业务状态，避免重复副作用。

## 13. Trace 如何跨 MCP Client/Server？

Client 在 `mcp.call` Span 中注入 W3C `traceparent`，自定义 httpx Client 把 Header 发到 Server，ASGI 插桩创建 SERVER Span。集成测试断言两端 Trace ID 相同，而不是只检查日志里有一个字符串。

## 14. Langfuse 与 OpenTelemetry 如何分工？

OTel 负责应用/传输 Trace；Langfuse 适配器记录模型名称、Token、成本、延迟和输入/输出摘要。默认不记录原始 Prompt，也不把每次 MCP 调用伪装成模型调用。

## 15. 如何证明测试不是“内部函数自嗨”？

MCP 使用真实端口、Uvicorn 和官方 Client；数据库/图/向量/空间扩展使用真实容器。全量 126 项测试通过，另有独立 11 场景 Testcontainers 系统评测。

## 16. 有什么负结果？

合成多跳集合 Recall@10：Vector-only 0.50、Graph-only 1.00、Fused 0.8333，融合并未最好。航线两个小样例与最近邻距离相同，没有虚构优化率。

## 17. 当前最大的工程债是什么？

SDK 暂无直接注册既有 Tool 对象的公开 API，使用了明确标注的 `_tool_manager._tools`；两个 MCP Client 封装也有重叠。前者需要升级兼容测试，后者可简单合并，都不需要引入新框架。

## 18. 如何参考旧项目而不变成拼凑？

只复用已验证的设计模式，例如注册表、Grant、Outbox 和故障测试；传输、鉴权和状态模型按本项目统一契约重写。来源与许可证记录见 `NOTICE.md`，没有复制限制公开分发的源码。

## 19. 为什么没有继续堆 YOLO、ByteTrack、K8s、Temporal？

它们不是当前 MCP 工程主线的必要依赖。本次定稿明确不接入模型权重、不训练、不真飞，也不把可选扩展写成已验收能力。

## 20. 如果让你继续迭代，第一步做什么？

统一 Runtime 的 LangGraph 单入口，并把剩余进程内 MCP 写样例迁移到 PostgreSQL；然后做真实 Keycloak Token 获取联调。不会先加更多业务工具。
