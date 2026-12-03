# 简历文案与证据映射

> 建议表述为“实习期间自主预研并完成后端原型与仿真验证”，不要写成生产上线或真实无人机接入。

## 推荐项目描述

**SkyOps Agent｜无人机巡检 Agent 后端自主预研（Python / FastAPI / LangGraph / MCP / PostgreSQL）**

- 基于官方 MCP Python SDK 搭建 Streamable HTTP 工具服务，集中管理 Server/Client/OIDC 配置，注册 12 个严格 Schema 工具；实现工具白名单、统一错误/审计信封、原始参数校验和配置化 Client 生命周期，并以真实 MCP Client 完成协议互操作测试。
- 使用 LangGraph + PostgreSQL Checkpointer 实现可中断/恢复的 Agent 运行链路，将图状态与审批、Grant、Outbox 等权威业务事实分离，验证跨实例恢复、审批拒绝和恢复后副作用不重复。
- 接入 RS256 OIDC/JWKS、RBAC 与工具级 Scope，写操作增加一次性 Grant、参数摘要绑定和幂等控制；Outbox 通过行锁、租约、Fence 与 ACK 覆盖重试、崩溃和结果未知场景。
- 建立 OpenTelemetry Client/Server Trace 传播、Langfuse 模型摘要适配和不可变 Run Manifest；使用 Testcontainers 完成 11 个系统场景，最终全量 127 项测试通过。

## 可选扩展句（空间允许才使用）

- 扩展 Neo4j/pgvector GraphRAG 与 PostGIS/A*/OR-Tools 工具样例，保留同条件基线和负结果，未将合成实验包装为生产指标。

## 每项对应的代码证据

| 简历声明 | 代码 | 测试/报告 |
|---|---|---|
| MCP 配置与 12 工具 | `config/mcp.server.json`、`src/skyops/mcp/server.py` | `test_mcp_protocol.py`、真实 smoke |
| 严格 Schema/白名单 | `_StrictModel`、`StrictTool`、`enabled_tools` | `test_mcp_config.py`、额外字段协议测试 |
| OIDC/Scope | `src/skyops/mcp/auth.py`、`security/oidc.py` | `test_mcp_auth.py`、`test_oidc_http.py` |
| LangGraph 恢复 | `src/skyops/runtime/graph.py` | `test_runtime_graph.py` |
| Grant/Outbox | `services/approval_service.py`、`services/outbox_service.py` | `test_approval_outbox.py` |
| OTel/Langfuse | `observability/` | `test_otel_mcp.py`、`test_observability.py` |
| 11 场景与 127 测试 | `eval/run.py`、`tests/` | `docs/reports/step9-eval.json`、最终验证记录 |
| GraphRAG 负结果 | `src/skyops/knowledge/`、`eval/graphrag_eval.py` | `docs/reports/graphrag-eval.json` |

## 不应写入简历的内容

- “已接入真实无人机”“生产环境稳定运行”“支撑公司真实巡检任务”。
- 未实测的成功率、延迟优化、成本下降或路径优化百分比。
- 已接入 YOLO/VLM、ByteTrack、训练/推理平台、K8s/Temporal；本次均未验收。
- 把参考项目历史指标或许可证受限源码写成本项目独立成果。
