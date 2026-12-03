# 技术复盘

## 做得好的部分

- **主线清晰**：官方 MCP SDK、集中配置、严格 Schema、显式注册、OIDC/Scope、真实 Client、OTel 和协议测试形成完整工程闭环。
- **权限分层**：HTTP 身份、工具 Scope、业务 Grant 是三层，不用一个 `is_admin` 混过去。
- **恢复边界明确**：LangGraph Checkpointer 负责图恢复，PostgreSQL 负责业务事实，Outbox 负责可靠副作用。
- **测试不是装饰**：真实 PostgreSQL、Neo4j、pgvector、PostGIS 和 MCP Client 均有容器/网络测试。
- **保留负结果**：GraphRAG 融合未优于 Graph-only，航线样例未产生虚构优化率。

## 可以更简单的地方

- 早期曾同时保留同步 `TaskService.execute` 与 LangGraph 路径，后续应让 Runtime API 只保留一个图入口，Service 退化为仓储。
- MCP `_tool_manager._tools` 是 SDK 私有适配点；功能可用，但升级成本高，应持续跟踪公开 Tool 注册 API。
- `ObservedMCPClient` 与 `ConfiguredMCPClient` 有重叠，后续可保留后者并传入 tracer，减少重复封装。
- MCP 示例写工具的部分存储仍是进程内协议样例；简历不能把它们描述为完整生产工单系统。
- 航线、GraphRAG 是扩展样例，不应继续挤占 MCP 主线的学习和维护时间。

## 如果继续做，优先级是什么

1. 将 Runtime API 统一为 LangGraph 单入口。
2. 把剩余 MCP 写入样例迁移到 PostgreSQL 事务仓储。
3. 用官方公开 Tool 注册 API 替换私有字段（SDK 提供后）。
4. 部署真实 Keycloak + MCP Client 做端到端 Token 获取，而不是只注入测试 Token。
5. 在确有需要时再评估视频回放与多模态，不预先引入权重和训练框架。

## 明确不做的事

- 不声称真实无人机接入、生产上线或公司历史指标。
- 不把内存仿真、GraphRAG 样例或航线优化写成真实业务能力。
- 不为“高级感”加入 Temporal、K8s、A2A、SFT/GRPO 或 CUDA。
- 不提交密钥、真实 SN、地址、公司数据、模型权重和现场日志。
