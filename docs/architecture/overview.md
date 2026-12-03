# SkyOps 架构总览（MCP 主线）

```mermaid
flowchart LR
  subgraph Client
    CFG[config/mcp.server.json]
    MC[ConfiguredMCPClient<br/>timeout + token env + traceparent]
  end

  subgraph MCP[MCP Resource Server]
    AUTH[Official AuthSettings<br/>OIDC TokenVerifier]
    FM[FastMCP<br/>Streamable HTTP / JSON / stateless]
    ST[StrictTool<br/>raw Schema + tool Scope]
    REG[Explicit registrations<br/>allowlist + version + envelope]
  end

  subgraph Tools[Deterministic tool implementations]
    READ[Read-only fixture/knowledge tools]
    WRITE[Write tools<br/>Grant + idempotency]
    SIM[Pure in-memory Simulator]
    GR[Neo4j / pgvector GraphRAG]
  end

  subgraph Runtime[Agent runtime]
    API[FastAPI]
    LG[LangGraph<br/>interrupt / resume]
    DB[(PostgreSQL<br/>business facts + checkpoint)]
    OB[Outbox lease / fence / ACK]
  end

  OT[OpenTelemetry<br/>client + ASGI server spans]
  LF[Langfuse adapter<br/>model metadata only]

  CFG --> MC
  MC -->|initialize / tools.list / tools.call| AUTH
  AUTH --> FM --> ST --> REG
  REG --> READ
  REG --> WRITE
  WRITE --> SIM
  READ --> GR
  API --> LG --> DB
  LG --> OB
  MC -. trace context .-> OT
  FM -. ASGI spans .-> OT
  LG -. model metadata .-> LF
```

## 为什么这样分层

| 层 | 负责 | 不负责 |
|---|---|---|
| MCP 配置 | 非密连接、鉴权、白名单和超时配置 | 保存 Token、私钥 |
| MCP Transport | 协议协商、HTTP 会话、Bearer 身份验证 | 具体业务审批 |
| StrictTool | 原始参数、Scope、统一错误边界 | 模拟模型推理 |
| 工具函数 | 确定性的查询或受控副作用 | 自己解析 JWT、重复做 Schema 检查 |
| LangGraph | Agent 节点编排、interrupt/resume | 替代审批/工单/Outbox 权威表 |
| PostgreSQL | 业务事实、Grant、Outbox、Checkpoint | 保存 MCP Token |
| Simulator | 可重复的动作与故障回放 | 真实设备 I/O |

## 一次标准 MCP 调用

```mermaid
sequenceDiagram
  participant C as ConfiguredMCPClient
  participant H as HTTP/Bearer middleware
  participant S as FastMCP Session
  participant T as StrictTool
  participant F as Tool function

  C->>H: initialize (Bearer + traceparent)
  H->>H: RS256 / issuer / audience / exp
  H->>S: authenticated initialize
  C->>S: tools/list
  S-->>C: strict input schemas
  C->>S: tools/call(name, arguments)
  S->>T: raw arguments + request context
  T->>T: Pydantic extra=forbid
  T->>T: required tool scope
  T->>F: validated call
  F-->>C: versioned result / stable business error
  C->>C: close session, streams and HTTP client
```

## 安全边界

- `REAL_DEVICE_WRITE_ENABLED=false`，仿真包由 AST 架构测试禁止网络与设备 SDK。
- MCP 写工具的 Scope 通过不代表允许写入，仍须通过 Grant、参数绑定和幂等检查。
- LangGraph 恢复不能重新执行已完成副作用。
- 录像回放、模型适配器和真实设备均未伪装成本次已验收能力。

## 关键源码入口

1. `src/skyops/mcp/server.py`：工具注册与 Server。
2. `src/skyops/mcp/config.py`：配置模型。
3. `src/skyops/mcp/client.py`：Client 生命周期。
4. `src/skyops/mcp/auth.py`：官方 TokenVerifier 适配。
5. `src/skyops/runtime/graph.py`：LangGraph 中断恢复。
6. `src/skyops/services/approval_service.py`：审批 Grant。
7. `src/skyops/services/outbox_service.py`：可靠副作用。
8. `tests/integration/test_mcp_*.py`：真实协议验收。
