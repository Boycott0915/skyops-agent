# 数据模型与一致性约束

## 1. 存储原则

- PostgreSQL 是业务权威数据库；LangGraph 自有 Checkpoint/Store 表独立管理。
- 主键优先 UUIDv7/ULID；外部可见 ID 使用带前缀的稳定字符串，如 `task_...`。
- 所有时间使用 UTC `timestamptz`，不依赖本地时区。
- JSONB 仅保存可演进的小结构，核心关联、权限和状态必须关系化。
- 大对象使用 `content_sha256` 与受控 URI 引用，禁止把图片/长报告塞进状态快照。

## 2. 核心实体

| 实体 | 关键字段 | 约束与用途 |
|---|---|---|
| `principals` | `principal_id, kind, subject, status, scopes, created_at` | OIDC `sub` 映射；不保存密码；区分发起人与审批人 |
| `assets` | `asset_id, site_id, asset_type, serial_no, location, metadata, status` | `(site_id, serial_no)` 唯一；位置与状态校验 |
| `tasks` | `task_id, requester_id, source_workorder_id, goal, constraints, current_state, version, created_at, updated_at` | 乐观并发；`source_workorder_id + requester_id` 可防重复来源任务 |
| `runs` | `run_id, task_id, attempt_no, graph_version, manifest_hash, status, started_at, ended_at` | `(task_id, attempt_no)` 唯一；每次重新执行为新 Attempt |
| `missions` | `mission_id, task_id, mission_seq, airport_id, drone_sn, route_id, status, receipt_summary` | `(task_id, mission_seq)` 唯一；同一 `drone_sn` 仅允许一个活动 Mission |
| `evidence_items` | `evidence_id, task_id, kind, uri, content_sha256, source, confidence, observed_at, metadata` | 来源、时间、置信度与 hash 必填；支持图/文/遥测/模型观测 |
| `route_plans` | `route_id, mission_id, version, waypoints, constraint_digest, algorithm_version, distance_m, energy_wh, valid_until` | 每次修改产生新版本，不能原地篡改已审批版本 |
| `approvals` | `approval_id, task_id, intent_digest, requester_id, reviewer_id, status, expires_at, decided_at` | 发起人与审批人不同；一个活跃意图仅一个有效审批 |
| `execution_grants` | `grant_id, approval_id, mission_id, intent_digest, status, issued_at, expires_at, claimed_at, used_at` | 短期、一次性、绑定意图与 Mission；状态机固定 |
| `work_orders` | `workorder_id, task_id, external_key, status, priority, evidence_summary, created_at, closed_at` | `external_key` 唯一；创建与更新幂等 |
| `task_events` | `event_id, task_id, seq, event_type, actor, payload, created_at` | `(task_id, seq)` 唯一；SSE 按 seq 读取，支持断线续读 |
| `outbox_messages` | `outbox_id, event_id, destination, status, attempts, lease_owner, lease_until, fence, next_retry_at` | 租约与 Fence；业务提交与 Outbox 同事务 |
| `tool_calls` | `call_id, run_id, tool_name, schema_version, args_digest, result_digest, status, duration_ms, created_at` | 保存摘要和结果，不保存敏感原文；支持审计和回放 |
| `idempotency_records` | `scope, idempotency_key, request_hash, state, response_ref, expires_at` | `(scope, idempotency_key)` 唯一；同键不同 hash 拒绝 |
| `asset_facts` | `fact_id, asset_id, value, source_ref, valid_from, valid_to, version, confidence, supersedes_id` | 长期事实有来源、时效、版本和人工纠正，不无痕覆盖 |
| `run_manifests` | `run_id, manifest_json, manifest_hash, created_at` | 不可变；记录所有影响复现的版本 |

## 3. 逻辑 ERD

```mermaid
erDiagram
    PRINCIPALS ||--o{ TASKS : requests
    TASKS ||--o{ RUNS : attempts
    TASKS ||--o{ MISSIONS : schedules
    TASKS ||--o{ EVIDENCE_ITEMS : collects
    MISSIONS ||--o{ ROUTE_PLANS : versions
    TASKS ||--o{ APPROVALS : requires
    APPROVALS ||--o{ EXECUTION_GRANTS : derives
    MISSIONS ||--o{ EXECUTION_GRANTS : authorizes
    TASKS ||--o{ WORK_ORDERS : produces
    TASKS ||--o{ TASK_EVENTS : emits
    TASK_EVENTS ||--o{ OUTBOX_MESSAGES : delivers
    RUNS ||--o{ TOOL_CALLS : audits
    RUNS ||--|| RUN_MANIFESTS : versions
    ASSETS ||--o{ TASKS : inspected_by
    ASSETS ||--o{ ASSET_FACTS : remembers
```

## 4. 状态枚举

- Approval：`PENDING / APPROVED / REJECTED / EXPIRED / INVALIDATED`
- Grant：`ISSUED / CLAIMED / USED / EXPIRED / REVOKED`
- Outbox：`PENDING / DELIVERING / RETRY / DELIVERED / DEAD`
- Idempotency：`STARTED / COMPLETED / OUTCOME_UNKNOWN`
- Evidence：`candidate / verified / rejected` 由独立字段或核验记录表达，不能由模型自报改变。

## 5. 事务边界

### 创建任务

同一事务写入 `tasks + runs + task_events + idempotency_records`，提交后才对外可见。重复请求读取已有响应，不重新执行。

### 审批与 Grant

- 审批事务校验当前意图摘要、审批人资格、任务状态和有效期。
- Grant 签发/领取使用行锁或 Advisory Lock、唯一约束与状态条件更新。
- 不允许在数据库事务中调用模型、MCP 或真实设备。

### 执行与回执

- 执行台账和 Outbox 先落库，再调用仿真/外部适配器。
- 回执使用唯一键去重；接收回执、更新 Mission、追加事件在同一事务完成。
- 结果未知保留 `OUTCOME_UNKNOWN` 和对账任务，禁止盲目重写为失败并重发。

## 6. 隐私、保留与删除

- 日志/Trace 保存参数摘要与 hash，不保存 Token、完整 Prompt 中的敏感信息或图片 Base64。
- Checkpoint、Trace、图像与长期事实分别设置保留期限；撤销权限后，历史引用需重新校验。
- 新项目仅使用合成数据；真实公司数据若未来接入，必须另行评审脱敏、保留和访问范围。
