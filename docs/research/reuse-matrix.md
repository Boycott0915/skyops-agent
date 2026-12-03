# Step 1：参考项目复用矩阵

> 原则：参考架构与验证方法，避免无目的地复制代码。许可证未明确或禁止公开分发的内容，不进入公开产物。

## 总览

| 来源 | 可直接学习的实现 | 需要改造或独立实现 | 明确不采用 |
|---|---|---|---|
| DevSupport AI | 状态图组织、追问、专业 Agent 并行、工具注册、Trace 持久化、低置信建单 | 更严格的 State/Reducer；Postgres Checkpointer；结果未知处理；MCP 网络协议；OIDC/Grant；OTel | MySQL 绑定、DashScope 强绑定、语义缓存作为默认优化、React 页面与具体 API 诊断业务 |
| AIOps / TraceOps | `Diagnosis`、证据列表、执行台账、白名单 Hook、低置信转人工、故障脚本 | 用独立 LangGraph + MCP 替代 Claude SDK 总控；将白名单扩展为 Grant/Route 校验；保留“代码记录真实执行”原则 | 一期不引入 Claude Agent SDK、K8s、GitHub 自动修复、SFT/GRPO/vLLM 训练部分 |
| Nexus Agent Platform | Grant 的意图摘要/资格/过期/单次消费；Outbox 租约/Fence；Worker 恢复和协议测试 | 用 SkyOps 领域重写；参考 conformance 场景设计；对照官方 MCP 规范修正自定义实现 | Temporal、OPA、Node BFF、多语言控制面、完整前端、全部责任单元与生产平台复杂度 |
| 原飞行工单 | 业务字段、优先级与时效语义、上游回调需求 | 内存任务状态改为数据库权威状态；回调改为可审计 Outbox；增加权限与恢复 | 不复制当前已删除源码，不在原目录恢复，不沿用“模型结果即任务完成” |
| 原 dotting | 机场注册表、任务归属、回复去重、看门狗、快照、失败回退 | 合成机场/无人机 ID；仿真回执与幂等；将真实硬件经验转为可测故障场景 | 不读取/复制现场凭据、真实 SN、图片、模型权重、运行日志、真实飞行配置 |
| Agentic RL 扩展 | 环境快照、reset、Verifier、负例和轨迹留痕思路 | 仅用于设计 Simulator 和结果验证，不做训练 | 所有训练、Reward、veRL、权重、历史曲线与训练指标 |

## 按目标模块的具体决策

### Runtime / LangGraph

- **参考**：DevSupport 的 Supervisor 状态图与 Nexus 的恢复 conformance。
- **独立实现**：SkyOps 的状态集合、Reducer、节点幂等、Attempt/Run、业务事实与 Checkpoint 分工。
- **原因**：DevSupport 没有编译期 Checkpointer；Nexus 的 Temporal 方案超出当前需要。

### MCP / 工具治理

- **参考**：DevSupport 的 Registry/Schema/超时/审计，TraceOps 的只读 RAG 工具，Nexus 的固定协议和 Grant。
- **独立实现**：官方 SDK + Streamable HTTP；标准错误、版本、Scope、连接恢复、结果 Schema 与协议测试。
- **原因**：三个项目分别解决局部问题，直接拼接不能形成一致协议边界。
- **实际保留**：DevSupport 的 ToolSpec 注册表/统一入口思想，改写为 `registrations + StrictTool`；Nexus 的固定工具白名单与 Grant 思路，接入官方 MCP SDK。
- **实际新增**：`config/mcp.server.json`、官方 `TokenVerifier + AuthSettings`、配置化 Client、工具级 Scope 与真实 401/Scope/Trace 测试。
- **代码复制情况**：本轮没有直接复制参考项目源码；仅复用设计模式，避免许可证不清的代码进入公开产物。

### 权限与审批

- **参考**：Nexus `product_grants.py` 的意图摘要、角色、时效和单次领取。
- **独立实现**：巡检专用的 Approval/Grant，绑定 Mission、RoutePlan 和参数版本。
- **原因**：原实现与订单示例、租户和平台控制面高度耦合，不能原样套用。

### 幂等与 Outbox

- **参考**：Nexus 的租约、Fence、ACK 和数据库事务；原飞行工单回调需求。
- **独立实现**：写任务与 Outbox 简化版本，结果未知先对账；MVP 交付目标是 Simulator。
- **原因**：Nexus 的作者隔离 Outbox 不是通用 Relay，不能误用；旧工单内存状态不可恢复。

### 证据与仿真

- **参考**：TraceOps 的 Diagnosis、执行台账和故障注入，dotting 的真实回执与看门狗，Agentic RL 的环境快照。
- **独立实现**：可重置 Simulator、合成机场/设备/工单、可编程故障、确定性回执和独立 Verifier。
- **原因**：既要复用真实工程经验，也要让测试在无硬件环境重复运行。

### 可观测

- **参考**：DevSupport TraceCollector、Nexus 回放和证据投影。
- **独立实现**：标准 OTel Span + Langfuse + Run Manifest。
- **原因**：数据库 Trace 不能覆盖 MCP 跨进程传播，Langfuse 也不能替代业务 Outbox。

### GraphRAG / 航线 / 视觉

- **当前不实现**：只预留工具接口和 Phase C 验收，不在一期伪造这些能力。
- **后续参考**：DeepKnowledge 的图与向量协作、EvidenceMesh 的权限与统一证据、PostGIS/OR-Tools 官方资料、dotting 的视频状态机。

## 许可证与来源记录要求

- AIOps 自定义授权允许个人学习修改，但禁止公开分发；不得将其源码直接发布到公开仓库。
- DevSupport/Nexus 当前未检测到统一 LICENSE，不默认可自由复制和分发。
- 对任何实际保留的代码片段，必须在 `NOTICE.md` 或模块来源表中记录：来源路径、作者、许可证、修改内容和测试证据。
- 新项目不复制 dotting 的配置、图片、权重或现场数据；参考文档时必须避免泄露私有信息。

## 范围复核结论

一期只继承四类经验：**显式状态图、可信执行台账、审批/幂等、真实故障验证**。其他内容按阶段扩展，避免把多个完整项目再次拼成缺乏清晰边界的大工程。
