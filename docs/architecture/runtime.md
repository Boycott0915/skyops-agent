# 运行时架构与状态机

> 本文同时包含目标运行语义。当前 LangGraph 教学图、TaskService 审批闭环和独立 MCP Server 均已分别验证，但尚未统一成一个完整 Runtime 调用链；具体覆盖差异见 `docs/research/tutorial-technology-comparison.md`。

## 1. 组件边界

```mermaid
flowchart LR
    U[Inspector / Reviewer / Operator] --> A[FastAPI API + 有序事件轮询]
    A --> R[LangGraph Worker]
    R --> M[MCP Client]
    M --> AS[Asset MCP Server]
    M --> KS[Knowledge MCP Server]
    M --> RS[Route MCP Server]
    M --> MS[Mission MCP Server]
    R --> P[(PostgreSQL Business Facts)]
    R --> C[(LangGraph Checkpointer / Store)]
    MS --> S[Deterministic Simulator]
    AS --> P
    KS --> P
    RS --> P
    R --> O[OpenTelemetry + Langfuse]
    A --> O
    M --> O
    S --> O
```

- **API**：鉴权、输入校验、幂等请求接入、事件查询，不直接执行 Agent 副作用。
- **Runtime**：唯一编排入口；通过 MCP Client 调用工具，禁止绕过 MCP 直接调用其业务实现。
- **MCP Servers**：提供受限能力；服务端再次验证 Scope、Schema、版本和任务归属。
- **Simulator**：可重置、可故障注入的独立状态环境，不代表真实无人机。
- **PostgreSQL**：业务权威事实；Checkpointer 保存图执行快照，不能替代审批、执行回执和工单事实。
- **观测**：API/Worker/MCP/Simulator 通过 Trace ID 关联，敏感值不进入 Trace。

一期采用模块化单体与独立 MCP Server。只有确实出现独立扩缩容或权限隔离需求时，才讨论进一步拆分。

## 2. 统一任务状态

`Task.current_state` 是唯一编排状态；Mission、WorkOrder、Approval、Grant 各自保存专业状态，不能用一张大而全的状态字段互相覆盖。

### 主状态集合

- 进行中：`INTAKE`、`CLARIFYING`、`EVIDENCE_COLLECTING`、`DIAGNOSING`、`PLANNING`、`VALIDATING`、`WAITING_APPROVAL`、`EXECUTING`、`VERIFYING`、`CANCELLING`
- 人工处理：`MANUAL_REVIEW`
- 终态：`SUCCEEDED`、`FAILED`、`CANCELLED`

终态默认不可继续执行；人工修正必须创建新 Attempt/Run，不修改历史 Run。

### 正常路径

```mermaid
stateDiagram-v2
    [*] --> INTAKE
    INTAKE --> CLARIFYING: required fields missing
    INTAKE --> EVIDENCE_COLLECTING: input complete
    CLARIFYING --> EVIDENCE_COLLECTING: clarification accepted
    EVIDENCE_COLLECTING --> DIAGNOSING: evidence packet complete
    EVIDENCE_COLLECTING --> MANUAL_REVIEW: evidence insufficient
    DIAGNOSING --> PLANNING: candidate accepted
    DIAGNOSING --> MANUAL_REVIEW: low confidence
    PLANNING --> VALIDATING: candidate version created
    VALIDATING --> WAITING_APPROVAL: deterministic checks passed
    VALIDATING --> MANUAL_REVIEW: no feasible plan
    WAITING_APPROVAL --> EXECUTING: valid grant claimed
    WAITING_APPROVAL --> MANUAL_REVIEW: rejected / expired
    EXECUTING --> VERIFYING: expected receipt observed
    EXECUTING --> MANUAL_REVIEW: outcome unknown after reconciliation
    VERIFYING --> SUCCEEDED: final state verified
    VERIFYING --> MANUAL_REVIEW: verification failed
    MANUAL_REVIEW --> EVIDENCE_COLLECTING: operator supplies new evidence
    MANUAL_REVIEW --> FAILED: reviewer closes task
```

### 取消与失败

- 非终态收到有效取消请求后进入 `CANCELLING`；正在执行的步骤按能力决定“安全停止”或“执行后对账”，不能假装瞬时取消。
- 未产生外部副作用且资源释放完成后进入 `CANCELLED`。
- 不可恢复的程序/数据错误进入 `FAILED`；可重试的上游错误遵循预算和退避，不直接终态化。
- `MANUAL_REVIEW` 可以补证据后恢复，也可由审核者关闭为 `FAILED`。

## 3. 关键不变量

1. 每次状态迁移必须携带 `event_id`、旧版本、新版本和 actor；重复事件返回已保存结果。
2. 任务使用 `version` 做乐观并发控制，不允许两个 Actor 同时推进同一版本。
3. `EXECUTING` 前必须同时满足：当前意图未变、校验通过、Grant 有效、资源归属正确、当前状态合法。
4. Grant 只能消费一次；`ISSUED → CLAIMED → USED` 不可倒退，过期/撤销后不能执行。
5. 审批后意图摘要不一致时，审批与 Grant 全部失效，返回校验或重新审批，而不是沿用旧结果。
6. 外部写入结果未知时，不自动重发；先查询幂等记录/执行台账/上游状态。
7. 模型候选诊断、候选计划和候选航线都不能直接成为已执行事实。
8. 执行台账由代码生成，最终状态由独立 Verifier 判定。
9. 真实 MQTT 未启用前，任何真实设备写入都必须被硬编码开关阻止。
10. 所有重试有次数、退避、总预算和截止时间；禁止无限循环。

## 4. Run、Checkpoint、Store 与业务事实

| 数据 | 保存位置 | 作用 |
|---|---|---|
| LangGraph State 与节点快照 | Checkpointer | 恢复图执行、人工中断和调试 |
| 跨任务设备事实/用户偏好 | Store + 来源/版本/有效期 | 长期记忆，需冲突与纠正处理 |
| Task/Mission/WorkOrder/Approval/Grant | 业务数据库 | 权威业务状态与权限判断 |
| Event/Outbox/Receipt/ToolCall | 业务数据库 | 有序事件、交付和回执对账 |
| 图像/长报告/模型大输出 | 内容寻址对象存储或本地受控目录 | 避免 Checkpoint 膨胀，保存 hash 和来源 |
| Run Manifest | 业务数据库 + 不可变文件 | 关联代码、模型、Prompt、Schema、索引、策略和数据版本 |

`thread_id` 使用稳定的 `task_id`；每次人工修正或重新执行创建新的 `run_id` 与 Attempt，保留历史。

## 5. 重试与结果未知规则

- 只读工具可按错误类型进行有限退避重试。
- 写工具只在仍持有有效幂等键且已确认原请求未生效时重试。
- 超时、连接断开、进程崩溃后，如果无法判断请求是否到达，结果为 `OUTCOME_UNKNOWN`，先对账。
- MQTT QoS 1 只提供至少一次传输，不等于业务恰好一次；业务层仍需要幂等键、去重和执行台账。
- 历史 Replay 使用固化输入与外部结果，默认只读；重新执行必须创建新 Attempt 并重新授权。

## 6. 一期故障注入点

- API 接收前后重复提交。
- 证据收集、诊断、计划、审批、执行前后杀死 Worker。
- MCP 初始化失败、能力发现失败、版本不兼容、超时、非法结果。
- Grant 过期、审批后改参、Grant 重放。
- 仿真回执重复、丢失、乱序和错误设备回执。
- 服务重启、取消与迟到信号（设计场景；SSE 断连未列入最终验收）。
