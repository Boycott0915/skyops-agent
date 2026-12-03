# Architecture Decision Records

## ADR-001：使用 LangGraph，但把业务事实留在数据库

**决定**：使用 LangGraph StateGraph 管理不确定流程与中断，PostgreSQL 管理业务事实。

**原因**：项目需要可解释的节点、条件路由、Checkpoint 和 HITL，而不是继续扩大自研 `run()` 分支。Checkpointer 只解决图执行恢复，不能代替审批、幂等、Outbox 和回执。

**拒绝的替代**：仅用 LangChain 链式调用；用内存字典保存任务；把 JSONB 当作所有业务规则的唯一载体。

**后果**：需要显式定义 State、Reducer、节点幂等和恢复语义，并补充业务数据库约束。

## ADR-002：MCP 使用官方 SDK + Streamable HTTP

**决定**：工具通过真实 MCP Client/Server 提供，不使用进程内函数代替协议。

**原因**：新学习点是工具生命周期、发现、Schema、错误、权限、版本和网络失败处理，而不是“会写一个 Tool Decorator”。

**拒绝的替代**：只用 LangChain Tool；把 Claude SDK in-process MCP 当作完整协议实践；直接搬 Nexus 自定义协议而不核对规范。

**后果**：需要额外的协议互操作测试，但能形成可验证的工具边界。

**SDK 实现约束（Step 6 实测）**：FastMCP 的函数签名模型会在业务函数执行前丢弃额外字段，因此使用严格 `Tool` 子类，在过滤前用 Pydantic 校验原始参数。MCP Server 使用 `json_response=True + stateless_http=True`，仍是标准 Streamable HTTP；这既支持 JSON 响应，也避免测试结束后遗留 SSE 写入任务。Step 8 最终验收确认 Client/Server Trace Context 传播；独立工具调用无关联业务 Run 时 `run_id=null`。

## ADR-003：模块化单体，不先做微服务和 Temporal

**决定**：API/Worker 保持模块化单体，MCP Server 按安全边界独立；暂不引入 Temporal、K8s 或多语言控制面。

**原因**：当前最大风险是状态、权限、幂等与证据正确性，不是规模。Nexus 的完整平台结构适合参考，不适合作为起步依赖。

**后果**：部署与调试简单。若后续出现真实长任务规模、弹性与跨机恢复需求，再根据实测引入 Temporal/K8s。

## ADR-004：仿真器优先，模型与设备均可替换

**决定**：实现确定性 Simulator 与离线 Planner；真实 OpenAI 兼容模型和 MQTT 通过独立适配器接入，默认禁用真实设备写入。

**原因**：团队当前没有可重复的真实飞行环境，核心后端测试不能依赖硬件或收费模型。仿真器使异常与恢复场景可重复。

**拒绝的替代**：用模型文本模拟设备回执；把模拟结果写成真实生产结果；直接复制 dotting 的现场配置。

**后果**：必须在文档中永久保留“仿真不等于真实飞行”的边界。

## ADR-005：OpenTelemetry 负责系统链路，Langfuse 负责模型调用

**决定**：OTel 跟踪 API/Worker/MCP/Simulator，Langfuse 记录模型/Prompt/Token/成本与评估关联。

**原因**：DevSupport 的数据库 Trace 与 Langfuse 的 LLM 视角各有价值，但单一日志表不足以证明跨进程链路。

**后果**：需要 Trace Context 传播、脱敏、Run Manifest 和回放设计。若本地资源不足，可先禁用 UI，但测试必须验证标准 OTLP 事件而非自造日志格式。

## ADR-006：OIDC + RBAC + 一次性 Grant，而不是仅 JWT 登录

**决定**：使用标准 OIDC 提供者验证 JWT，按 Scope 控制工具；高风险执行还需一次性短期 Grant。

**原因**：用户登录、工具权限与单次危险操作授权是三个不同层面。Grant 绑定当前意图摘要，审批后改参必须失效。

**拒绝的替代**：把 `is_admin=true` 当作全部授权；把 Prompt 中的“禁止危险操作”当作安全边界；让审批人审批自己的任务。

**后果**：本地身份环境更复杂，但可以演示真实委托授权和权限穿透。

## ADR-007：PostgreSQL 先承载业务、Checkpoint 与基础检索

**决定**：一期先使用 PostgreSQL，避免同时维护多套数据库；GraphRAG 阶段再引入 Neo4j，空间阶段再启用 PostGIS。

**原因**：可靠执行和状态一致性优先于检索组件数量。简单检索、JSONB 与事务足以支撑最小闭环。

**后果**：一期检索能力刻意受限，不能用复杂 GraphRAG 结果宣传；扩展阶段按真实问题引入专门组件。

## ADR-008：参考项目只读，默认独立实现并记录来源

**决定**：参考项目保持只读。只有许可证和必要性都明确时才复用源码，其余按模块独立实现。

**原因**：AIOps 有禁止公开分发的自定义授权，DevSupport/Nexus 未发现统一许可证；同时避免项目成为多个教程的简单拼接。

**后果**：每项复用都记录来源、修改和测试。公开项目时优先采用自研代码与公开框架，不包含受限源码。
