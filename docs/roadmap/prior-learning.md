# 已有学习基础与当前新增范围

> 用途：防止把 Deep Research、拓业智询和黑马点评已经学过的内容再次搬进 SkyOps。  
> 原则：**已有知识复用和迁移，不重复做项目、不重复上课。**

## 1. Deep Research / 拓业智询已覆盖

### 本地 `deep-research-agent` 已核对源码

- 搜索：DuckDuckGo 召回、空结果与异常处理。
- 抓取：静态抓取与 Playwright 浏览器回退、导航噪音识别。
- 内容处理：DOM 快照用于交互，`extract_text` 用于正文提取。
- 安全：协议白名单、localhost/内网 SSRF 防护、敏感域名和登录态隔离。
- RAG：全文切块、Embedding 建索引、按主题检索、Rerank、引用报告。
- 观测与评测：CostTracker、TraceCollector，以及搜索/抓取/检索/端到端分层评测。

### 当前实习主项目已覆盖

- 6 类 Agent 与 Plan–Action–Reflect、共享 ResearchState、统一 `run()`。
- Web + 本地 Milvus、章节并行/递归溯源、Canonical URL 去重、多来源合并。
- 结构化输出容错、代码沙箱、Critic 质量门禁和人工复核。
- PostgreSQL JSONB 阶段检查点、`asyncio.Queue + SSE`。
- 规则 + LLM-as-a-Judge、私有化模型/Embedding/Rerank。

**因此不再在 SkyOps 重建：多 Agent 研究链、普通 RAG、网页抓取、引用报告、SSE、代码沙箱或离线质量评测平台。**

## 2. 黑马点评已覆盖

- Controller / Service / Mapper 分层、事务边界和命名规范。
- 唯一约束、条件 UPDATE、行锁、乐观/悲观并发控制。
- 幂等、库存守恒、预约与履约。
- Outbox / Inbox、至少一次投递、ACK、租约、owner、fence。
- Redis Lua / Stream / RocketMQ / Kafka 的可靠消息和恢复。
- 失败接管、补偿、只读对账、重复消息处理。

**因此不再把 Outbox 和事务当成新技术重学。**

SkyOps 只做迁移核验：

1. Java/MyBatis 的写法如何对应 Python/SQLAlchemy。
2. 过期 `DELIVERING` 为什么需要被新 owner 接管——已由 `978e838` 修复并测试。
3. Grant 与任务状态为什么必须同一事务提交——已由 `38a2fa0` 修复并测试。

这三项是代码审查和迁移练习，不是另开一套 Outbox 课程。

## 3. 当前真正新增的学习重点

| 技术 | 当前学习原因 |
|---|---|
| **MCP / FastMCP / Streamable HTTP** | 学习工具如何注册、发现、调用和关闭，不重复普通 Function Calling 业务 |
| **严格 JSON Schema / 原始参数校验** | 学习工具边界的参数约束和错误分类 |
| **OIDC / RBAC / 工具 Scope** | 学习标准身份和工具级授权，区别于已有登录 token 经验 |
| **一次性 Approval Grant 的 MCP 场景** | 将审批/幂等知识应用到 MCP 写工具，不重做可靠消息项目 |
| **LangGraph 原生 Checkpointer / interrupt** | 对照已有 JSONB 检查点，学习框架原生中断和恢复语义 |
| **OpenTelemetry / traceparent** | 学习跨 MCP Client/Server 的标准 Trace 传播 |
| **Testcontainers / 定向故障回归** | 用真实依赖验证新边界，不重复建设评测平台 |

当前 Codex 三课顺序保持：

```text
MCP 工具调用
→ 一次性审批
→ Trace 排查失败调用
```

后续只补 LangGraph 原生恢复语义，不另起 Deep Research 或 Outbox 教学。

## 4. 不重复但可以做的一次性对照

- 用 Deep Research 的 `research()` 对照 SkyOps 的 MCP 工具：研究编排与标准工具协议分别解决什么问题。
- 用拓业智询的 JSONB 检查点对照 LangGraph Checkpointer：自研阶段恢复与框架图恢复有什么不同。
- 用黑马 `claimOutboxBatch` 对照 SkyOps `OutboxService.claim`：比较 SQL 条件和 fence，不重新讲消息队列原理。
- 用黑马 `closeExpiredOrder` 对照 Grant 事务：比较“满足条件才写”和“写入与事件一起提交”。

每项对照以能指出文件、条件和测试为结束，不继续扩展业务。
