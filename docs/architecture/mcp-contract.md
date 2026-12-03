# MCP 工具与协议契约

## 1. 协议要求

- 使用官方 MCP Python SDK 与 **Streamable HTTP**，通过真实网络客户端完成 `initialize`、`tools/list`、`tools/call` 和关闭生命周期。
- 非密配置集中在 `config/mcp.server.json`，由 Pydantic 严格加载；Token 只从环境变量读取。
- 传输鉴权使用官方 `TokenVerifier + AuthSettings`，工具级 Scope 在统一 `StrictTool` 注册层执行。
- 进程内函数调用不能替代协议验收；单元测试与协议互操作测试分开。
- 服务声明协议/实现版本；每个响应包含 `schema_version`、结果与可审计元数据。
- 输入使用严格 JSON Schema：默认 `additionalProperties: false`，限制字符串长度、枚举、数值范围和数组大小。
- 错误区分协议错误、参数错误、权限错误、业务冲突、上游超时、上游不可用和结果未知。
- 服务与客户端均校验 Tool Schema、结果 Schema、Task/Run 归属与 Scope。
- 不把任意 Shell、SQL、URL、文件路径或自由飞控命令暴露为通用工具。

## 2. Server 划分

| Server | 职责 | 一期实现 |
|---|---|---|
| Asset | 设备、站点、历史工单与当前状态 | 合成 fixture 数据 |
| Knowledge | 手册与证据检索 | 受控检索；GraphRAG 扩展已接入 `knowledge.query` |
| Route | 候选航线生成与确定性校验 | MCP 中保留 fixture 契约；独立扩展含 A*/OR-Tools |
| Mission | 仿真执行、审批后任务提交、回执读取 | 协议样例与 Simulator，不连接真实无人机 |

## 3. 工具清单

| Tool | 权限 | 输入关键点 | 输出与副作用 |
|---|---|---|---|
| `asset.get` | `asset:read` | `asset_id` | 返回授权设备；无写入 |
| `asset.search` | `asset:read` | `site_id?, asset_type?, query?, limit` | 返回受限列表，限制上限 |
| `workorder.search` | `workorder:read` | `asset_id?, status?, time_range?, limit` | 返回历史工单及来源，不代表当前事实 |
| `manual.search` | `knowledge:read` | `query, asset_type?, limit` | 返回文档片段、版本、页码与引用 |
| `knowledge.query` | `knowledge:read` | `asset_id, query, limit` | 图路径与向量候选经 RRF/重排，返回来源列表 |
| `telemetry.get` | `asset:read` | `asset_id, window` | 返回合成遥测及时间范围 |
| `route.plan` | `route:write` | `asset_ids, constraints` | 创建新候选 RoutePlan 版本，不执行 |
| `route.validate` | `route:write` | `route_id, expected_version` | 返回合法/非法及全部原因，不自动修复 |
| `mission.simulate` | `mission:simulate` | `simulation_id, mission_id, route_version, fault_profile` | 只改变指定仿真快照；可确定性回放 |
| `workorder.create` | `workorder:write` | `task_id, idempotency_key, priority, evidence_ids` | 进程内幂等协议样例，返回样例 ID；未迁移到业务数据库 |
| `mission.submit` | `mission:write` + 有效 Grant | `mission_id, route_version, grant_id, idempotency_key` | 协议样例只验证 Grant 并返回 accepted；拒绝无 Grant/过期/改参/重复请求 |
| `receipt.get` | `mission:read` | `mission_id, cursor?` | 查询实际回执，不推断成功 |

## 4. 写工具专项约束

### `workorder.create`

- `idempotency_key` 必填，服务端再校验任务归属和 Scope。
- 同键同请求返回已保存结果；同键不同请求哈希返回冲突。
- 禁止通过重试制造重复工单。

### `mission.submit`

- 不接受自由航点数组；只能引用已校验的 `mission_id + route_version`。
- Grant 必须绑定当前意图摘要、Mission、RoutePlan、请求人、审批人、工具版本和有效期。
- 只能一次性消费；结果未知时通过 `receipt.get` 对账。
- 即使演示环境也必须执行同一套权限与状态校验，避免形成“先绕过再说”的代码路径。

## 5. 统一结果形态

```json
{
  "schema_version": "skyops.tool-result.v1",
  "tool": "asset.get",
  "tool_version": "1.0.0",
  "run_id": null,
  "data": {},
  "warnings": [],
  "error": null,
  "audit": {
    "duration_ms": 0,
    "request_digest": "sha256:...",
    "result_digest": "sha256:..."
  }
}
```

异常时不将业务异常伪装成 `data.success=true`。协议层与业务层错误均带稳定机器码，返回给模型的文本不得包含凭据、内部 SQL 或敏感路径。

独立 MCP 调用没有关联业务 Run 时 `run_id` 保持 `null`；上层 Runtime 应将真实执行记录与 Trace 关联，不能把客户端自称的 ID 当作权威执行事实。服务采用 JSON 响应与无状态模式，仍属于 Streamable HTTP，且必须通过真实客户端验证。

完整配置、启动、注册、鉴权和生命周期说明见 `docs/mcp/README.md`。

## 6. 协议测试矩阵

- 正常初始化、能力发现和调用。
- 协议版本不兼容、重复/非法会话。
- 未初始化调用、未知工具、错误 JSON-RPC 字段。
- 参数缺失、额外字段、越界、错误类型。
- 未授权、Scope 不足、跨 Task/租户访问。
- 工具超时、结果 Schema 错误、服务重启与连接恢复。
- 写工具重放、同键不同参数、Grant 过期、结果未知。
- Trace ID 在 Client/Server 间传播，敏感值不出现在日志中。
