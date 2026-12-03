# Step 8 验证记录

> 日期：2026-12-03  
> 状态：**已完成**

## 交付物

| 模块 | 文件 | 技术点 |
|---|---|---|
| OTel | `src/skyops/observability/otel.py` | Provider、OTLP 导出、FastAPI/ASGI 插桩、W3C `traceparent`、错误状态 |
| MCP 链路 | `src/skyops/observability/mcp_client.py` | 真实 HTTP 客户端携带 Trace Context；MCP 错误可定位 |
| Langfuse | `src/skyops/observability/model_trace.py` | Langfuse 3.15 `start_generation`；模型/Token/成本/延迟/摘要 |
| Run Manifest | `src/skyops/observability/manifest.py` + 迁移 `0004` | 版本化、内容哈希、不可变存储、回放禁用副作用 |
| 脱敏 | `src/skyops/observability/redaction.py` | 嵌套配置和日志敏感键递归脱敏 |
| 部署 | `deploy/observability/` + Compose `observe` profile | 可选 OTel Collector + Jaeger；Langfuse 通过环境变量接入 |

## 验证结果

```text
make lint: 通过（46 个源文件）
make test-all（真实 PostgreSQL）: 102 passed
  - 观测单元测试: 5 passed
  - Manifest 真实数据库测试: 1 passed
  - OTel + 真实 MCP 跨层测试: 1 passed
```

## 已验证

- 同一 root 下两次 MCP 调用均有 `mcp.call` Span。
- ASGI Server Span 的 trace ID 与 root 一致，证明 `traceparent` 真正跨进程传播。
- 未知工具错误会把 Span 标记为非成功，不是只记一条日志。
- Manifest 内容哈希稳定，重复保存幂等，不同内容覆盖被拒绝。
- Replay 明确返回 `side_effects_enabled=false`，不重新执行。
- 密码、Authorization、API Key 等嵌套字段被脱敏。
- Langfuse 适配器记录模型用量，且不写原始 Prompt。

## 本步处理的兼容问题

- 新版 `streamable_http_client` 接收 `http_client` 而非 `headers`；改为显式创建带 Trace Context 的 httpx Client，避免使用弃用别名。
- LangGraph 上游 warning 仍为已知非阻塞项；未把它伪装成已修复。

## 部署边界

- OTel Collector/Jaeger 是可选 profile，未启动时不影响离线测试。
- Langfuse 服务未默认启动；适配器用 fake client 验证，不能据此宣称 Langfuse 生产部署完成。

## 结论

Step 8 验收完成，进入 Step 9：一期系统评测与发布候选。
