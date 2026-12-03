# 参考教程与 SkyOps 技术覆盖对照

> 核对日期：2026-12-03  
> 目的：回答“教程强调的技能点，我们是否用了同类方法，以及能否在本项目学习”。  
> 状态含义：**一致**＝可直接学习同类核心方法；**部分**＝只覆盖子集或采用替代实现；**未覆盖**＝SkyOps 未实现，可能需回原项目学习。
>
> 注意：“SkyOps 未覆盖”不等于“用户没学过”。Deep Research/拓业智询已覆盖多 Agent、普通 RAG、SSE、沙箱和离线评测，黑马点评已覆盖事务/Outbox；这些不重复搬入 SkyOps，详见 `docs/roadmap/prior-learning.md`。

## 1. 总结结论

1. **MCP 网络工程主线与官方 v1.30 方法一致**：FastMCP、Streamable HTTP、ClientSession、httpx 自定义 Client、TokenVerifier/AuthSettings、结构化结果与真实协议测试均使用官方 API。
2. **LangGraph 的持久化与 HITL 方法与官方一致**：StateGraph、AsyncPostgresSaver、thread_id、interrupt、Command(resume) 和节点幂等均有真实数据库测试。
3. **FastAPI、Pydantic、SQLAlchemy/asyncpg、Alembic、pytest/Testcontainers、OTel 是标准用法**，可以学习后端工程基础。
4. **DevSupport 的多 Agent/RAG/缓存/前端并未全部覆盖**；我们只复用工具注册、图编排、Trace 和评测思想。
5. **AIOps 的 Claude Agent SDK、K8s 真实故障、代码修复 Agent 未覆盖**；我们学习的是硬权限、执行台账和异常评测。
6. **Agentic RL 的 SFT/GRPO、数据生产、veRL、CUDA、vLLM 全部未覆盖**，SkyOps 不能替代该训练教程。
7. **Harness 只覆盖 Grant/Outbox/恢复的简化版**；多语言平台、完整资格体系、Temporal 和真实外部交付未覆盖。
8. **旧 flight-order 的 FastAPI/状态/重试可学习；dotting 的真实 DJI/MQTT、视频、YOLO/VLM 不可在 SkyOps 学习。**

因此，SkyOps 适合作为** Agent 后端 + MCP 网络工具治理 **学习项目，不是所有参考项目的合并替代品。

## 2. 实际核对的资料

| 资料 | 实际读取情况 |
|---|---|
| MCP Python SDK v1.30.0 | GitHub tag README、`docs/server.md`、`client.md`、`authorization.md`、`testing.md` |
| MCP 最新 main | 已看到 v2 高层 `Client` 等新 API；不与我们锁定的 v1.30 混用 |
| LangGraph 官方 | Persistence、Interrupts 文档 |
| Langfuse 官方 | Instrumentation、手动 Observation、W3C Trace、flush/shutdown 文档 |
| DevSupport | README 与 Supervisor、Registry、RAG、Cache、Trace、Auth、Eval 源码 |
| AIOps | README 与 SDK Runner、Diagnose、Hooks、Remediation、RAG、Code Fix、Eval 源码 |
| Agentic RL | docs/README、复现指南、数据增强方案及目录结构 |
| Harness | 使用说明、Grant、Outbox、MCP、Postgres/Temporal conformance 源码 |
| flight-order-agent | README 与既有代码盘点 |
| dotting | README、command_watchdog 文档与源码目录；未复制真实配置/SN/数据 |

**资料缺失边界**：DevSupport README 声称有 31 篇 `docs/tutorial/`，但当前包没有 `docs/`；Harness 说明也明确教学文章在包外。因此本报告只声称核对了实际存在的 README 和源码，没有假装读过缺失教程。

## 3. MCP 官方教程逐项对照

官方版本说明：v1.30 README 明确 v1 是维护线、v2 是当前稳定线；本项目依赖 `mcp>=1,<2`、实测 1.30.0。学习时使用 **https://py.sdk.modelcontextprotocol.io/v1/**。

| 官方技能点 | 官方方法 | SkyOps 方法 | 结论 |
|---|---|---|---|
| 最小 Server | `FastMCP` | 相同 | **一致** |
| Tool 入门 | `@mcp.tool()`，docstring 变描述 | 新增 `examples/mcp_quickstart/server.py` 完全采用该方式 | **一致** |
| 生产工具注册 | 官方 decorator 即可 | 核心服务用 `Tool.from_function + StrictTool + 显式注册表`，增加原始校验/Scope | **部分：有意加固，使用 SDK 私有适配点** |
| Resource | `@mcp.resource()` | 入门示例有 `skyops://guide/{topic}` | **入门已覆盖；核心服务未暴露业务 Resource** |
| Prompt | `@mcp.prompt()` | 入门示例有 `review_tool` | **入门已覆盖；不调用真实模型** |
| Client | `streamable_http_client + ClientSession` | `ConfiguredMCPClient` 和测试使用同一组合 | **一致** |
| HTTP Header/超时 | 自定义 `httpx.AsyncClient(http_client=...)` | 相同，Token 从环境变量读取 | **一致** |
| 生命周期 | initialize → list/call → 关闭 async context | 相同，并断言 Uvicorn 线程退出 | **一致且验收更强** |
| Streamable HTTP | 官方推荐生产使用 | 相同 | **一致** |
| 无状态 JSON | 官方文档推荐 `stateless_http=True + json_response=True` | 完全相同 | **一致** |
| 输入 Schema | 根据类型注解/Pydantic 生成 | 相同，另加 `extra=forbid` 原始参数校验 | **一致并加固** |
| 输出 | 返回带类型注解的结构化对象 | `dict[str, Any]` 统一信封，含 structuredContent | **一致** |
| 工具错误 | `ToolError` / `isError=True` | Schema/Scope 用 ToolError；业务结果使用稳定 error code | **一致并区分业务失败** |
| Resource Server | `TokenVerifier + AuthSettings` | `mcp/auth.py` 使用相同接口 | **一致** |
| audience/resource | URL resource 时可启用 `validate_token_resource=True`；自有 aud 标识可由 verifier 校验 | 我们 aud=`skyops-api`，不是 URL；显式 false，由 OIDCVerifier 校验 aud | **与官方建议一致** |
| OAuth Client 自动流程 | `OAuthClientProvider`、redirect/callback | 未实现，只注入已有 Bearer Token | **部分；完整授权码流程需学官方 simple-auth** |
| 官方测试 | 内存 connected session 适合快速单测 | 我们主要使用真实 TCP + 官方 Client | **一致且多一层网络互操作** |
| Inspector/Claude 接入 | MCP Inspector、`claude mcp add` | 文档给出官方能力，但未做专门 UI 验收 | **部分，不影响协议学习** |
| Context 进度/日志 | `Context`、report_progress、logging callback | 未作为教学主线 | **未覆盖** |
| Sampling/Elicitation/Roots | 官方高级能力 | 未实现 | **未覆盖，且当前项目不需要** |
| 自定义 lifespan 资源共享 | 组合 session manager 与应用 lifespan | Uvicorn/SDK 生命周期已测；未实现共享 DB lifespan 教程 | **部分** |

### 关于“规范配置组”的准确说法

`config/mcp.server.json` 是 **SkyOps 自己的类型安全配置约定**，不是 MCP 协议规定的通用配置文件。MCP 标准化的是网络协议和能力协商；各客户端的 `mcpServers` JSON 格式仍可能不同。本项目可学习“如何把配置集中并严格校验”，不能把它说成跨客户端官方标准。

### MCP 入门过渡已补齐

`examples/mcp_quickstart/` 现有真实 Tool、Resource、Prompt 与 Client 往返测试。推荐顺序：

```text
官方风格 examples/mcp_quickstart
  → config/mcp.server.json
  → 核心 StrictTool/注册表
  → OIDC/Scope
  → OTel
  → 异常与协议测试
```

## 4. DevSupport AI 教程/源码对照

| DevSupport 技能点 | 它的实现 | SkyOps | 覆盖判断 |
|---|---|---|---|
| FastAPI/Pydantic | REST、DI、登录、租户上下文 | APIRouter、Depends、Pydantic、OIDC Principal | **一致** |
| LangGraph 编排 | 意图→追问/缓存→专业 Agent→建单→汇总→安全 | StateGraph、条件边、审批中断、Verifier | **核心一致** |
| 多 Agent 并行 | `asyncio.gather` 调诊断/账单/RAG | 没有多专业 Agent 并行 | **未覆盖** |
| 意图识别/实体补齐/追问 | LLM 分类、会话实体、clarify 节点 | 只有状态与人工中断，无真实 LLM 意图 | **未覆盖** |
| 可恢复 Checkpoint | `g.compile()` 无持久 Checkpointer | `AsyncPostgresSaver`、跨图实例恢复 | **SkyOps 更适合学这一点** |
| 工具 Registry | ToolSpec、超时、重试、高风险隔离、脱敏日志 | 显式注册、严格 Schema、Scope、Grant、结果摘要 | **思想一致，传输和权限更完整** |
| 混合 RAG | Milvus 向量 + jieba/BM25 → RRF → GTE Rerank | Neo4j 图路径 + Hashing 向量 → RRF → Lexical 基线 | **部分：只可直接学 RRF/证据融合** |
| BM25/Milvus/真实 Embedding | 实际使用 | 未使用；Hashing 不是语义模型 | **未覆盖** |
| 语义/路由缓存 | Redis、query embedding、租户隔离、近似 LRU | 未实现 | **未覆盖** |
| 会话记忆 | 会话历史与实体存储 | Checkpointer 是图恢复，不是同类聊天记忆 | **未覆盖** |
| 模型路由/真实成本 | 小模型/大模型分工、DashScope Token | 只有 Langfuse 元数据适配，无真实模型路由 | **部分/默认未启用** |
| Trace | 自研 AgentTrace 落 MySQL | OTel Span + Langfuse 适配 + Manifest | **目标一致，标准实现不同** |
| 输出脱敏/安全审查 | 最终 security 节点固定串行 | 递归 redaction、默认不存原始 Prompt | **原则一致** |
| Eval | 意图/实体/引用/转人工/脱敏指标 | 正常/故障/权限/并发系统评测 | **方法一致，指标对象不同** |
| Benchmark | 并发与缓存前后性能 | 只有小规模场景延迟，不做性能承诺 | **部分** |
| SSE/React 工作台 | 对话 SSE 与 React Flow 页面 | 当前事件接口是 JSON 轮询；无前端 | **未覆盖** |

**关键学习建议**：要学多 Agent、真实 LLM 意图、Milvus/BM25/GTE、Redis 缓存和前端，应读 DevSupport 对应源码；要学持久恢复、OIDC 和 MCP 网络权限，则读 SkyOps。

## 5. AIOps 故障诊断与修复项目对照

| AIOps 技能点 | 它的实现 | SkyOps | 覆盖判断 |
|---|---|---|---|
| Claude Agent SDK | query 异步消息、ClaudeAgentOptions、Skills、Hooks | 未依赖 Claude SDK | **未覆盖** |
| 结构化模型输出 | JSON Schema + Pydantic + 错误回喂重试 + fallback | Pydantic 输入/结果严格，但无真实模型输出重试 | **部分** |
| SDK 成本/轮数/超时 | max_turns、max_budget、asyncio.timeout、usage | MCP 有超时；无模型 max_turns/真实预算 | **部分** |
| PreToolUse 硬 Hook | 锚定正则 + 目标白名单 + allow/deny | 不提供任意 Shell；用工具白名单、Scope、Grant 限窄入口 | **硬约束原则一致，实现不同** |
| 执行台账 | Hook 真正放行时记录，不信模型自述 | Simulator/PostgreSQL 事件和回执由代码记录 | **一致** |
| 低置信转人工 | confidence 阈值和 fallback | MANUAL_REVIEW/OUTCOME_UNKNOWN，但无模型置信度 | **部分** |
| Agentic RAG | Claude 自主决定调用 in-process MCP 工具 | 有 `knowledge.query` 网络工具，但无模型自主选择闭环 | **部分** |
| in-process MCP | `create_sdk_mcp_server` 挂进 Claude | 独立 Streamable HTTP Client/Server | **不同层级；SkyOps 学网络协议更合适** |
| Milvus/BGE 记忆 | 本地 BGE、HNSW、历史诊断写入 | Neo4j/pgvector + 非语义 Hash 基线 | **不同实现，语义检索未覆盖** |
| Agent Skills | `.claude/skills` 按需加载 | 未实现 | **未覆盖** |
| 代码修复 Agent | clone→改码→build/test→PR | 未实现 | **未覆盖** |
| Docker/K8s 真实故障 | 真工作负载、OOM、kubectl/docker 白名单处置 | Docker 只承载测试依赖；无真实故障处置 | **未覆盖** |
| 场景 Eval | expected.json、真实 Agent、成本/降级 | 真实服务/数据库系统场景，无模型质量指标 | **方法一致** |

**关键学习建议**：AIOps 的强项是“真实 Agent 使用工具完成诊断/修复”；SkyOps 的强项是“把工具暴露、权限、幂等和恢复做成可验证后端”。二者互补，不是同一实现。

## 6. Agentic RL 项目对照

该项目覆盖：

1. 种子生成、参数化/组合/历史反演。
2. 质量过滤、MD5/BGE 去重、分层 train/held-out。
3. 真实教师轨迹采集、ToolUse/ToolResult 配对、Hook 判定采集。
4. 拒绝采样、污染剔除、负证据/低置信/效率样本设计。
5. 渐进式前缀拆分、LLaMA-Factory 格式。
6. Qwen LoRA Cold Start SFT。
7. 三层 Reward、细粒度信用分配、防 hacking、组内方差。
8. veRL 多轮 ToolAgentLoop、vLLM rollout、GRPO。
9. LoRA/FSDP checkpoint 合并、vLLM 服务化。
10. 多档真实评测、消融、数据泄漏与 RAG 污染排查。

**SkyOps 对上述训练技术均为未覆盖。** 可迁移学习的只有“合成环境、故障注入、Verifier、保留负结果、评测防泄漏”这些思想。本项目没有轨迹采集器、训练样本、Reward、LoRA、GRPO、GPU 或 vLLM 实现，不能使用该项目的历史训练数字作为本项目成果。

**要学这些内容必须回到 `aiops-agentic-rl-main` 并准备相应模型、数据和 GPU。**

## 7. Harness Agent Platform 对照

| Harness 技能点 | 它的实现 | SkyOps | 覆盖判断 |
|---|---|---|---|
| Grant | 意图/政策/资源/资格/期限复核，数据库唯一消费 | approval + intent digest + 行锁 + 单次消费 | **核心一致但明显简化** |
| 审批人资格 | 当前成员、角色、有效期、撤销复核 | 当前请求角色与禁止自审 | **部分** |
| Outbox | 作者隔离、FOR UPDATE SKIP LOCKED、租约/Fence/ACK | 同类 SQLAlchemy 实现 | **核心一致** |
| 真实外部投递 | 明确隔离且示例不实际外发 | 同样没有真实上游投递 | **都不能宣称完整 Relay** |
| Worker 恢复 | Postgres + Temporal 进程重启、信号去重、迟到信号 | LangGraph 跨实例恢复与副作用测试 | **目标一致，框架不同** |
| 取消/迟到信号 | Temporal cancel/fence/late signal conformance | API 取消和状态机，无 Temporal 全场景 | **部分** |
| MCP | 手写固定 JSON-RPC/Session/工具包络 | 官方 SDK + Streamable HTTP | **实现不同；SkyOps 更贴近官方教程** |
| 身份/租户 | organization/tenant/project、成员资格、实例归属 | OIDC subject/roles/scopes 和任务归属 | **部分** |
| 不可变事实/材料 | 内容寻址、来源包、复杂证据闭环 | Run Manifest、事件、摘要，规模较小 | **部分** |
| 多语言/前端/完整平台 | Java/Go/Python、Node、前端、部署脚本 | 只有 Python 后端 | **未覆盖** |
| Temporal/OPA | 实际平台组件 | 未引入 | **未覆盖** |

**关键学习建议**：SkyOps 适合先理解 Grant/Outbox 的最小不变量；Harness 适合进一步学习完整资格体系、责任边界和多进程/Temporal conformance。不能说两者实现深度相同。

## 8. 旧飞行工单项目对照

| 旧技能点 | SkyOps 对应 | 判断 |
|---|---|---|
| FastAPI 接任务/查询 | `api/tasks.py` | **一致并增强权限/校验** |
| Pydantic 请求响应 | 全项目使用 | **一致** |
| 内存任务状态 | PostgreSQL 权威状态与事件 | **更可靠，方法升级** |
| LangChain + GLM 结构化判断 | 无真实模型调用 | **未覆盖真实模型部分** |
| httpx 异步回调 + 重试 | Outbox 只做到租约/ACK，不实际外发 | **部分** |
| 日志与状态排查 | JSON 日志、OTel、事件 | **一致并增强** |
| 失败不假成功 | MANUAL_REVIEW、OUTCOME_UNKNOWN、Verifier | **一致并增强** |

SkyOps 可以替代它的**后端可靠性和工程结构**学习，但不能证明原真实模型或上游回调已复现。

## 9. dotting 真实设备/视觉项目对照

| dotting 技能点 | SkyOps 对应 | 判断 |
|---|---|---|
| 指令看门狗、ACK 超时、有限重发 | Simulator 故障、Outbox 租约/重试 | **可靠性思想一致** |
| reply 去重 | 确定性 receipt_id 去重 | **一致的最小仿真** |
| expected_id 归属门控 | Principal 任务归属、Grant 任务绑定 | **原则一致** |
| WAIT 自愈/状态回退 | 状态机、MANUAL_REVIEW、取消 | **简化对应** |
| 多机场注册表 | 合成 fixture | **只保留数据结构思想** |
| DJI SDK/MQTT/RTMP/真实飞控 | 明确禁用 | **未覆盖** |
| 视频帧管线、有界队列、流重连 | 未实现 | **未覆盖** |
| YOLO/OBB、VLM、框选变焦、检测几何 | 未实现 | **未覆盖** |
| 训练数据/现场图片/权重 | 未复制、未提交 | **未覆盖且不应混入本项目** |

要学真实设备或视觉，必须回到 dotting 的隔离环境；SkyOps 只能学对应的后端可靠性抽象。

## 10. 通用技术栈最终矩阵

| 技术 | SkyOps 可学习程度 | 实际入口 |
|---|---|---|
| Python 3.12 / uv / 锁文件 | **完整基础用法** | `pyproject.toml`、`requirements.lock`、Makefile |
| FastAPI / Pydantic | **完整基础用法** | `api/`、`core/errors.py` |
| SQLAlchemy async / PostgreSQL | **事务、行锁、唯一约束、并发** | `db/`、`services/` |
| Alembic | **真实迁移升降级** | `migrations/`、Step 2 证据 |
| LangGraph | **StateGraph、Reducer、PostgreSQL、interrupt/resume** | `runtime/graph.py`、`test_runtime_graph.py` |
| 多 Agent/真实 LLM 意图 | **未覆盖** | 回 DevSupport |
| MCP v1 Tools | **完整网络工程主线** | `mcp/`、`test_mcp_*.py` |
| MCP Resource/Prompt | **官方风格入门已覆盖** | `examples/mcp_quickstart/` |
| MCP OAuth 自动授权码/Sampling/Elicitation | **未覆盖** | 官方 simple-auth 与高级文档 |
| OIDC/JWT/RBAC | **真实 RS256/JWKS 校验与 Scope** | `security/`、`mcp/auth.py` |
| Keycloak 完整 Token 获取 | **部分** | 有 Compose；测试注入临时 Token |
| OpenTelemetry | **真实 MCP Client/Server Trace** | `observability/otel.py`、`test_otel_mcp.py` |
| Langfuse | **适配器级** | 真实 API 方法存在；测试用 fake client，未起 Langfuse 服务 |
| Neo4j/pgvector | **真实容器基础用法** | `knowledge/`、`test_graph_stores.py` |
| Milvus/BGE/BM25/GTE/Redis | **未覆盖** | 回 DevSupport/AIOps |
| PostGIS/Shapely | **真实空间查询与几何样例** | `route/geo.py`、`test_postgis.py` |
| A*/OR-Tools | **可运行算法样例** | `route/planner.py`、`eval/route_eval.py` |
| Testcontainers/系统 Eval | **完整基础方法** | `eval/run.py`、集成测试 |
| React/前端 | **未覆盖** | 回 DevSupport/Harness |
| Claude Agent SDK/Skills | **未覆盖** | 回 AIOps |
| Temporal/K8s/Serverless | **未覆盖** | 回 Harness/AIOps 或官方教程 |
| SFT/GRPO/veRL/CUDA/vLLM | **未覆盖** | 回 Agentic RL |
| DJI/MQTT/视频/YOLO/VLM | **未覆盖** | 回 dotting |

## 11. 最终学习路径

### 路径 A：Agent 后端 + MCP（SkyOps 最适合）

```text
examples/mcp_quickstart（Tool/Resource/Prompt）
→ config + StrictTool + Client 生命周期
→ OIDC/Scope + Grant
→ LangGraph Checkpointer + interrupt
→ Outbox + 故障注入
→ OTel + Eval + Bad Cases
```

### 路径 B：DevSupport 多 Agent 客服

先掌握路径 A 的 FastAPI/LangGraph 基础，再回原项目学习：意图与实体、并行专业 Agent、Milvus/BM25/GTE、Redis 缓存、真实模型路由、React 和模型质量 Eval。SkyOps 不覆盖这些完整能力。

### 路径 C：AIOps 诊断修复

先掌握路径 A 的工具权限和台账，再回原项目学习 Claude SDK、Skills、PreToolUse、真实 Docker/K8s 故障、代码修复和 PR。不要从 SkyOps 推断自己已会 Claude Agent SDK。

### 路径 D：Agentic RL

它是独立训练路线：数据工程 → 轨迹采集 → SFT → GRPO → vLLM → 真实多档评测。SkyOps 只能提供环境/Verifier 的前置概念，不能替代任何训练实践。

### 路径 E：真实设备与视觉

回到 dotting 的硬件/视频/模型教程，遵守安全与数据隔离。SkyOps 的真实设备开关永久默认关闭。

## 12. 一致性修正要求

本次对照发现文档中若干早期目标不应被读作最终能力：

- Step 10 实际没有 BM25，应写“图 + 向量 + RRF + Lexical 基线”。
- 当前事件接口是 JSON 轮询，不应把 SSE 断线续读列为已验收。
- MCP 的 route/workorder/receipt 部分仍是进程内样例，不应写“真实数据库 ID”。
- LangGraph 教学图与数据库 ApprovalService 是两条示例路径，不应描述为已完全统一。
- ADR 中“Step 8 注入 Run ID”不是最终工具行为，应改为 Trace 已验证、run_id 无业务关联时为 null。

这些修正与 `docs/engineering/retrospective.md` 中公开的工程债一致，不影响已通过的真实测试，但影响学习者对能力边界的理解。
