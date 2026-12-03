# SkyOps Agent 实施计划

> 目标：从 0 到 1 建设一个可运行、可恢复、可审批、可观测的无人机巡检 Agent 后端项目，作为实习期间自主预研成果，最终替代简历中较浅的飞行工单与自动打点描述。
>
> 当前阶段只聚焦 Agent 后端。SFT/GRPO、CUDA、K8s/Serverless、A2A 暂不进入核心范围。

## 项目与目录边界

- 新目标项目：`/mnt/d/Desktop/agent/project/skyops-agent/`
- 参考项目：`/mnt/d/Desktop/agent/project/reference-projects/`
- 原打点项目：`/mnt/d/Desktop/dotting/`
- 所有参考项目和旧项目默认只读，不直接修改。
- 新项目是独立实现，不复制粘贴后冒充自研；复用模块必须记录来源、许可证、修改点和验证结果。
- 不提交 API Key、Token、公司私有数据、真实无人机地址或其他凭据。
- 仿真、录像回放、真实设备接入必须在文档和简历中明确区分。

## 完成规则

1. 严格按里程碑顺序推进；需要调整顺序时先更新本文件并说明原因。
2. 每一步先写验收条件，再实现；完成后运行对应测试或演示。
3. 只有验收通过并留下证据，才能将 `[ ]` 改为 `[x]`。
4. 每步完成时记录完成时间、实际交付物、测试结果和遗留问题。
5. 测试未通过、外部依赖未验证或仅有设计文档时，保持未完成。
6. 参考项目历史指标不得作为本项目成果；所有指标必须来自本项目实测。
7. 大工程中优先完成纵向闭环，不在前期铺开 GraphRAG、路径优化和训练等全部能力。

## 当前状态

- **Step 0—Step 12 已全部完成；项目定稿，并完成参考教程/技术覆盖复核。**
- 最终全量测试通过；MCP 主线、学习文档、Bad Case、面试问答、简历证据与教程覆盖矩阵均已复核。
- Step 0 证据：`docs/research/code-inventory.md`；Step 1 证据：`SPEC.md`、`docs/architecture/`、`docs/adr/README.md`、`docs/research/reuse-matrix.md`、`docs/research/step1-review.md`。
- Step 2 证据：`docs/research/step2-verification.md`；Step 3 证据：`docs/research/step3-verification.md`。

---

## Phase A：盘点、规范与最小闭环

### Step 0：代码与运行条件盘点

- [x] **状态：已完成（2026-12-03）**
- 盘点参考项目的技术栈、目录、入口、依赖、数据库、外部模型、测试与许可证。
- 确认 `AIops-agent-main`、`aiops-agentic-rl-main`、`harness-agent-platform` 与飞书项目的对应关系。
- 盘点原飞行工单与 dotting 的真实能力和可复用边界，但不修改源码。
- 检查 Python/Docker/Node 等本机条件及离线运行可行性。
- 排查凭据与私有数据，建立禁止提交清单。
- **验收**：形成 `docs/research/code-inventory.md`，包含项目入口、核心模块、可运行性、风险和参考用途；所有目录均有实际读取证据。

### Step 1：目标范围、架构与复用矩阵

- [x] **状态：已完成（2026-12-03）**
- 明确一期用户故事、业务闭环、非目标、仿真边界和岗位能力映射。
- 定义 Task / Mission / Asset / Evidence / Approval / WorkOrder / Run / Event 等领域契约。
- 设计状态图、工具清单、数据库 ERD、异常分类和安全边界。
- 对参考项目逐模块列出“复用 / 改造 / 仅参考 / 不采用”。
- 编写关键技术 ADR：LangGraph、MCP、PostgreSQL、观测方案、仿真器、为何不用微服务与训练框架。
- **验收**：`SPEC.md`、架构图、状态图、ERD、ADR、复用矩阵一致，无未决的关键冲突。

### Step 2：独立工程骨架与质量门禁

- [x] **状态：已完成（2026-12-03）**
- 初始化独立项目及依赖管理，建立清晰模块边界。
- 配置 Ruff/Pyright 或等价静态检查、Pytest、环境模板、Docker Compose 基础依赖。
- 建立日志、配置、错误模型、数据库迁移和测试目录。
- 建立文档模板和提交规范。
- **验收**：干净环境可安装；空骨架测试、静态检查、容器依赖健康检查通过。

### Step 3：领域契约、仿真器与演示数据

- [x] **状态：已完成（2026-12-03）**
- 实现类型安全的领域模型、状态机约束和稳定 ID。
- 实现可重置的无人机/机场/工单仿真环境，支持状态快照和确定性回放。
- 内置脱敏/合成设备、地图、手册、工单与巡检用例。
- 支持超时、重复回执、断连、低电量、禁飞区等可控故障。
- **验收**：同一快照与动作序列可重复得到同一状态；危险/异常场景测试通过。

### Step 4：最小纵向业务闭环

- [x] **状态：已完成（2026-12-03）**
- 用 FastAPI 提供任务创建、查询、取消、事件读取接口。
- 第一版不依赖外部模型也可演示，模型适配层另行接入。
- 提供最小 CLI 或页面用于现场演示。
- **验收**：一条合成任务端到端成功；失败任务不假成功；接口、状态和仿真结果一致。

## Phase B：Agent 后端核心能力

### Step 5：LangGraph 状态图、持久化与人工中断

- [x] **状态：已完成（2026-12-03）**
- 实现独立的 LangGraph 教学图，明确 Node/Edge/Reducer；HTTP 任务闭环仍由 `TaskService` 推进，两者未统一入口。
- 接入 PostgreSQL Checkpointer，区分当前任务执行态与跨任务事实 Store。
- 实现 Interrupt/HITL、取消、幂等恢复和有序事件读取；SSE 流式接口未列入最终验收。
- 对副作用点建立确定性恢复规则。
- **验收**：在同一 saver 与 `thread_id` 上，新图实例可从审批中断继续；审批拒绝、重复恢复不重复执行副作用通过。未将重建图对象宣称为逐节点杀死真实 Worker。

### Step 6：MCP 工具体系与协议级测试

- [x] **状态：已完成（2026-12-03）**
- 使用 MCP Streamable HTTP 实现资产、工单、知识、航线、任务工具。
- 实现能力发现、JSON Schema、版本、超时、标准错误和审计。
- 建立 MCP Client/Server 生命周期：初始化会话，并在退出时关闭 HTTP、传输与会话资源；不宣称自动重连。
- 查询与写工具分离，未知工具、非法参数、旧版本、无权限均被拒绝。
- **验收**：真实 MCP 客户端互操作测试通过，不只测试内部 Python 函数；协议和异常用例有报告。

### Step 7：权限、审批与可靠副作用

- [x] **状态：已完成（2026-12-03）**
- 接入 OIDC/OAuth2 或明确的本地 OIDC 提供者，实施 RBAC/Scope。
- 实现最小权限、一次性 Approval Grant、关键参数哈希绑定与审批失效。
- 实现幂等键、事务性事实记录、必要的 Outbox/回执对账。
- 防止重复建单、重复下发、跨用户/机场/无人机串任务。
- **验收**：越权、重复提交、审批后改参、回执丢失、Worker 崩溃等测试通过。

### Step 8：OpenTelemetry 与模型观测

- [x] **状态：已完成（2026-12-03）**
- 建立 Trace/Span、跨 API/Worker/MCP 的上下文传播和错误事件。
- 接入 Langfuse 或等价模型观测，记录模型、Prompt、Schema、Token、延迟和成本。
- 实现 Run Manifest，关联代码、配置、模型、工具、索引和策略版本。
- 区分历史回放与重新执行。
- **验收**：一次任务可沿 Trace 定位到具体失败节点；同一输入可回放；敏感字段不进入日志。

### Step 9：一期系统评测与发布候选

- [x] **状态：已完成（2026-12-03）**
- 建立正常、异常、安全、恢复、并发和性能测试集。
- 使用 Testcontainers 或真实容器依赖做集成测试。
- 产出实际成功率、重复副作用、恢复、延迟和资源报告，保留负结果。
- 完成 README、部署、Runbook、演示、已知边界和故障排查文档。
- **验收**：干净环境按文档可复跑；全部一期验收通过后再标记为 Release Candidate。

## Phase C：差异化扩展（一期核心全部完成后才开始）

### Step 10：设备 GraphRAG 与混合检索

- [x] **状态：已完成（2026-12-03）**
- 建设设备—部件—缺陷—工单—规范图谱，处理实体对齐、来源、时效和权限。
- 融合图路径、向量、RRF 与透明 Lexical Reranker；BM25/语义 Reranker 未实现。
- 完成 Vector-only / Graph-only / Graph+Vector 同条件对照。
- **验收**：独立多跳测试集、有效引用、失败样本、延迟/成本报告齐全。

### Step 11：PostGIS 与约束航线工具

- [x] **状态：已完成（2026-12-03）**
- 实现 A* 绕行与 OR-Tools 多航点顺序/约束优化。
- 接入确定性航线校验和人工审批。
- **验收**：禁飞、低电、动态约束、无可行解测试通过；与基线比较并记录实测结果。

### Step 12：录像级多模态与项目定稿

- [x] **状态：已完成（2026-12-03）；范围已按主线复核调整**
- 本次定稿不接入 YOLO/VLM 权重、不做训练、不实现 ByteTrack；多模态仅保留后续接口方向，不列入本次验收。
- 用文档和架构守卫明确录像回放、纯内存仿真、真实设备之间的边界，不生成虚假模型能力或指标。
- 完成 MCP 主线架构图、核心 Bad Case、技术复盘和面试问答。
- 最后再评估简历替换文案，不提前写未实现成果。
- **验收**：演示可复现、证据可回查、文档与实现一致、简历每项均有代码或测试证据。

## 后续独立方向（不在本计划验收范围内）

- Agent 算法：SFT/LoRA、GRPO、轨迹数据、奖励模型。**仅保留后续精华待办 `docs/roadmap/post-training.md`，当前不启动。**
- 深度 Infra：K8s/Serverless、Temporal、vLLM/SGLang 源码与性能优化。
- 真实无人机生产接入、飞控安全和正式合规认证。

## 执行日志

| 步骤 | 状态 | 完成时间 | 验证证据 | 备注 |
|---|---|---|---|---|
| Step 0 | 已完成 | 2026-12-03 | `docs/research/code-inventory.md` | 只读盘点完成；Docker/Node/uv/Ruby 限制已记录 |
| Step 1 | 已完成 | 2026-12-03 | `SPEC.md`、架构/ADR/复用矩阵、`step1-review.md` | 一期范围与契约基线通过复核 |
| Step 2 | 已完成 | 2026-12-03 | `docs/research/step2-verification.md`；lint 通过，6 个测试在真实 PostgreSQL 上通过 | 迁移升降级、健康探针、应用启动均实测 |
| Step 3 | 已完成 | 2026-12-03 | `docs/research/step3-verification.md`；41 个测试在真实 PostgreSQL 上通过 | 仿真器、状态机、Grant、合成数据 |
| Step 4 | 已完成 | 2026-12-03 | `docs/research/step4-verification.md`；51 个测试在真实 PostgreSQL 上通过 | 闭环 API、幂等、故障不假成功、架构守卫 |
| Step 5 | 已完成 | 2026-12-03 | `docs/research/step5-verification.md`；57 个测试在真实 PostgreSQL 上通过 | interrupt 恢复、副作用不重复、跨实例恢复 |
| Step 6 | 已完成 | 2026-12-03 | `docs/research/step6-verification.md`；71 个测试通过，14 个真实 MCP 协议测试 | 11 个工具、严格 Schema、幂等/仿真/航线契约 |
| Step 7 | 已完成 | 2026-12-03 | `docs/research/step7-verification.md`；95 个测试通过 | OIDC/RBAC、Grant 单次消费、Outbox 租约/Fence |
| Step 8 | 已完成 | 2026-12-03 | `docs/research/step8-verification.md`；102 个测试通过 | OTel 跨进程传播、Langfuse、不可变 Manifest、只读回放 |
| Step 9 | 已完成 | 2026-12-03 | `docs/research/step9-verification.md`、`docs/reports/step9-eval.json`；104 个测试、11/11 系统场景 | 全新容器评测与发布候选 |
| Step 10 | 已完成 | 2026-12-03 | `docs/research/step10-verification.md`、`docs/reports/graphrag-eval.json`；111 个测试通过 | Neo4j/pgvector 实测、RRF、对照含负结果 |
| Step 11 | 已完成 | 2026-12-03 | `docs/research/step11-verification.md`、`docs/reports/route-eval.json`；126 个测试通过 | PostGIS/A*/OR-Tools 仅作工具样例，无虚构优化率 |
| Step 12 | 已完成 | 2026-12-03 | `docs/research/step12-verification.md`、`tutorial-technology-comparison.md`；127 个测试、21 个 MCP 专项、真实 smoke | 完成 MCP 配置/鉴权/Client/文档定稿；明确不验收多模态权重 |
| Codex 复核收尾 | 已完成 | 2026-12-03 | `docs/research/codex-followup-verification.md`；129 个测试、11/11 系统场景 | 补干净克隆文件、修 Outbox 到期接管与授权事务原子性 |
