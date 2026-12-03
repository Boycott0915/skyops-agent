# Step 0：代码与运行条件盘点

> 时间：2026-12-03  
> 范围：只读盘点，不修改任何参考项目或旧项目。  
> 目标项目：`/mnt/d/Desktop/agent/project/skyops-agent/`

## 1. 参考项目对应关系与结论

| 本地目录 | 对应项目/用途 | 当前完整度与主要约束 | 后续参考范围 |
|---|---|---|---|
| `reference-projects/DevSupport-AI/` | DevSupport AI，工单/技术支持 Agent | FastAPI + LangGraph + MySQL/Redis/Milvus + React。含 64 个 Python 文件、评估与压测脚本；常规 `test_*.py` 文件未发现。README 引用的完整 `docs/` 未随包提供，需以源码继续核对 | 状态图、追问、专业 Agent 并行、工具 Registry、SSE、Trace、低置信建单、模型分工 |
| `reference-projects/AIops-agent-main/` | TraceOps/AIOps 应用基础项目 | Claude Agent SDK + 结构化诊断 + 白名单处置 + Milvus/BGE + in-process MCP；含告警、评测、测试和故障脚本。依赖外部 Claude CLI；真实闭环还依赖 Docker/监控栈 | `Diagnosis`、执行台账、白名单 Hook、低置信转人工、RAG 工具、模拟故障与验收入口 |
| `reference-projects/aiops-agentic-rl-main/` | TraceOps 的 SFT/GRPO 扩展 | 含轨迹、Reward、veRL 适配、SFT/GRPO、部署与分组测试。`AIops-agent/` 子模块目录目前为空，但已有独立 `AIops-agent-main/` 可参考；训练不属于一期范围 | 一期仅参考环境快照、轨迹与 Verifier 思路；不开展训练。文档历史指标全部不继承 |
| `reference-projects/harness-agent-platform/` | Nexus Agent Platform 三语言代码包 | 含 Java/Go/Python、前端、Postgres/Temporal 部署和契约材料。Python 包约 134 个扁平化源文件，依赖 FastAPI、psycopg、Temporal 等；没有常规 `test_*.py`，但有真实进程/数据库/Temporal conformance 脚本 | Python Runtime、Grant、Outbox、MCP、恢复与回放。先读关键模块，不整体搬运 |
| `reference-projects/flight-order-agent/` | 原飞行工单 | 当前工作区的 `app/` 和测试源码均处于 Git 删除状态，只余 README/配置/文档；Git HEAD 中仍保存完整源码与测试 | 后续通过 `git show HEAD:<path>` 只读参考，不恢复原目录，不修改旧项目 |
| `/mnt/d/Desktop/dotting/` | 原无人机自动打点项目 | 排除缓存、构建和产物后约 126 个 Python 源文件；有 29 个 `test_*.py` 源文件。真实设备/MQTT/RTMP/激光测距当前不可用，只能离线测试与回放 | 多机场注册表、任务归属、回复看门狗、失败回退、证据快照与状态机经验；不复制现场配置 |

## 2. 各项目已实际读取的入口与证据

### DevSupport AI

- `README.md`：技术栈、启动依赖、端口、模型要求、评估入口。
- `backend/pyproject.toml`：Python >=3.11；FastAPI、LangGraph、SQLAlchemy、MySQL、Redis、Milvus、DashScope 等。
- `backend/app/agents/supervisor.py`：实际状态图包含 `load_context → intent → clarify/semantic_cache/specialists → ticket → summarize → security`；专业 Agent 用 `asyncio.gather` 并行。
- `backend/app/agents/state.py`：当前为 `TypedDict(total=False)`，字段多为可选；本项目需要更严格的不变量和 Reducer 设计。
- `backend/app/agents/supervisor.py` 的 `compile()` 未传 Checkpointer；其会话持久化不等于 LangGraph 任务恢复，不能直接作为断点续跑证据。
- `backend/app/tools/registry.py`：工具 Schema、超时、重试、高风险隔离和脱敏日志；重试未区分副作用/结果未知，需在新项目中改进。
- `backend/app/observability/trace.py`：TraceCollector 逐节点记录并写数据库；不是 OpenTelemetry 分布式追踪。
- `backend/eval/`、`backend/benchmark/` 存在；尚未运行，任何历史效果都不能直接引用。

### AIOps / TraceOps

- `AIops-agent-main/README.md`：运行分为快速逻辑演示和 Docker/K8s 真实环境，依赖 Claude CLI、Milvus、监控栈及可选 GitHub/飞书。
- `agent/run.py`：总控是朴素 async Python，覆盖去重、诊断、低置信逃生、线上处置和代码修复分支。
- `agent/core/schema.py`：Pydantic 与 JSON Schema 双约束；`executed_actions` 由代码台账回填而非模型自述，这是值得保留的可信边界。
- `agent/integrations/rag_tool.py`：通过 Claude SDK `create_sdk_mcp_server` 创建 **in-process MCP**，不是独立 Streamable HTTP MCP 服务；不能直接满足本项目协议学习全部目标。
- `AIops-agent-main/tests/`、`eval/`、`alerts/`、`scripts/` 已定位；尚未执行。
- `aiops-agentic-rl-main/docs/README.md`：训练项目真实/目标边界、分组测试约定和子模块关系已读取；其“439 通过/5 跳过”和训练指标均未在本机复验。
- `reward/`、`verl_adapter/`、`eval/` 等目录已定位，但一期不展开。

### Nexus / Harness Agent Platform

- `代码包使用说明.md`：Java/Go/Python 三语言、前端、SQL、部署和共享契约位置已确认。
- `platform/python/pyproject.toml`：Python >=3.11，固定 FastAPI、psycopg、Temporal 等版本；使用 uv.lock。
- `product_grants.py`：审批状态、意图摘要、有效期、审批人资格、单次领取、唯一约束均在数据库/代码层校验。
- `product_outbox_author.py`：`FOR UPDATE SKIP LOCKED`、租约、Fence 和 ACK 条件更新有真实实现；该文件是隔离作者侧交付控制，不是通用业务 Relay，应避免误用。
- `product_tool_mcp.py`：自定义固定 JSON-RPC/MCP 交互，协议版本 `2025-06-18`，具备初始化、工具发现、会话、授权和固定 Schema；并非直接使用官方 MCP Python SDK，学习时需与官方规范对照。
- `runtime_combined_conformance.py`：真实启动 Worker、Postgres/Temporal 场景，覆盖命令/信号去重、Worker 重启、取消和迟到信号；属于集成验证，不是纯单元测试。
- 项目复杂度高，后续只选 Python 的关键模块；Temporal、OPA、前端、多语言一致性都不是一期默认依赖。

### 原飞行工单

- README 声明的原链路：FastAPI 接工单 → LLM 判断 → 归一化 → 异步回调；原任务管理为内存状态。
- `git status --short` 显示 `app/`、`tests/` 多个文件被删除。
- `git ls-tree -r HEAD` 确认源码和测试仍在 Git 历史中。
- 当前不能把它视为可直接运行的完整包；不影响新项目从 0 到 1 设计。

### 原 dotting

- `README.md`、`AGENTS.md`、`docs/command_watchdog.md`、`SPEC.md` 等入口已确认。
- 原项目已有真实业务状态机、看门狗、归属门控、多机场切换和丰富测试，并非需要重写的“差项目”；但它不是新 Agent 后端项目的实现基础。
- 当前没有无人机、MQTT Broker、RTMP 推流和激光测距，不能做真实飞行验收。
- `config.yaml` 明确可能含现场 MQTT 密码、模型 Key、平台 Token；不读取、不复制、不打印这些值。
- 模型权重、现场图片、日志和运行产物不进入新仓库。

## 3. 本机运行条件

| 工具 | 当前结果 | 影响 |
|---|---|---|
| Python | `/usr/bin/python3`，3.12.3；pip 24.0 | 可满足参考项目 >=3.11 的声明；实际依赖兼容性需在新项目安装时验证 |
| Git | 2.43.0 | 可用于独立项目管理与只读历史检查 |
| Docker | 找到 Windows Docker 路径，但 WSL 报“未启用 Docker Desktop WSL integration” | **容器、Postgres、Temporal、Milvus 等集成验收暂不可用**；需用户启用后再执行 |
| Node.js | 当前 WSL 未发现可用 `node` | 前端暂不作为一期核心；不能声称参考前端已运行 |
| npm/pnpm | 仅发现 Windows shim 路径 | 不能替代 WSL 中可用的 Node 运行时 |
| uv | 未安装 | Nexus 锁依赖及后续 uv 方案需另行安装或明确使用 pip |
| Ruby | 未安装 | Nexus 根目录启动脚本需要 Ruby，暂不能按原说明直接运行 |

因此，Step 0 只确认代码和条件，**没有把任何参考项目标记为“本机已跑通”**。

## 4. 许可证、保密与复用边界

- AIOps 应用和 Agentic RL 包均有自定义《授权条款》：允许个人学习、修改、求职展示及本人工作使用，但禁止转售、分发和将源码/文档公开发布。参考代码不得直接上传到公开仓库。
- DevSupport AI 和 Harness/Nexus 包当前未检测到明确 LICENSE 文件，不能默认其为可自由再分发的开源代码。
- 后续建立复用台账：来源文件、许可证、直接复用/参考/重写、修改内容、作者与版权声明。
- 若需公开展示 SkyOps，优先采用独立实现和公开开源框架；来源不清或禁止公开分发的代码不进入公开产物。
- 所有 `.env`、Key、Token、密码、现场地址、私有 SN/地图与业务数据都列入禁止提交项；示例仅使用合成数据。

## 5. 对新项目架构的直接影响

1. **不能直接拼包**：DevSupport 的 LangGraph 无 Checkpointer，TraceOps 是进程内 MCP，Nexus 又较重；三者必须按目标重新划分边界。
2. **一期采用模块化单体 + 独立 MCP Server + 仿真器**，避免一开始引入 Temporal、K8s 和多语言平台。
3. **所有模型均可替换/故障模拟**：核心测试不依赖付费模型；外部模型只通过 OpenAI 兼容适配层接入。
4. **可信执行记录由代码生成**：不接受模型自报“已执行/已完成”作为最终状态。
5. **先建纵向闭环和恢复测试**，GraphRAG、GIS 和视觉增强留到对应 Phase C。
6. **旧项目只读**：不恢复飞行工单被删源码，不修改 dotting；需要参考时记录具体历史版本和来源。

## 6. Step 0 验收结论

- [x] 参考项目目录、入口、依赖、测试与主要约束已盘点。
- [x] 本地项目与飞书项目对应关系已确认。
- [x] 原飞行工单源码缺失原因与 Git 历史可用性已确认。
- [x] dotting 的真实运行边界与敏感数据风险已确认。
- [x] 本机 Docker/Node/uv/Ruby 限制已记录，未虚假宣称运行成功。
- [x] 已形成后续复用边界和新项目架构约束。

**Step 0 完成。下一步是 Step 1：目标范围、状态图、领域契约、ADR 与复用矩阵。**
