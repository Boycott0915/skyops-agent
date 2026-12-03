# 参考与来源说明

本项目为独立实现。参考项目保持只读，未将许可证不明或限制公开分发的源码复制进本仓库。

## 设计模式来源

| 来源 | 参考内容 | 本项目实现 |
|---|---|---|
| `DevSupport-AI/backend/app/tools/registry.py` | ToolSpec 注册表、统一执行、超时/审计思想 | `registrations + StrictTool`；传输改为官方 MCP SDK |
| `DevSupport-AI/backend/app/agents/` | 显式状态图与节点职责 | 独立 LangGraph 状态与 PostgreSQL Checkpointer |
| `harness-agent-platform/platform/python/product_tool_mcp.py` | 固定工具白名单、严格输入、写操作 Grant | 官方 Streamable HTTP、Pydantic Schema、OIDC/Scope 与 Grant |
| `harness-agent-platform/platform/python/product_grants.py` | 意图摘要、过期、单次消费 | 独立 Approval/ExecutionGrant 数据模型与行锁 |
| `harness-agent-platform/platform/python/product_outbox_author.py` | 租约、Fence、ACK、恢复 | 独立 SQLAlchemy Outbox |
| MCP Python SDK v1.30.0（MIT） | Quickstart 的 Tool/Resource/Prompt 组织、ClientSession 与 Streamable HTTP 生命周期 | `examples/mcp_quickstart/` 按学习目标独立编写；核心服务使用同一官方 API |
| AIOps/TraceOps 参考包 | 证据、执行台账、故障验证 | 合成 Simulator 与 Verifier，不复制源码 |

## 许可证边界

- AIOps 参考包含自定义限制条款，禁止公开分发，不复制其源码。
- DevSupport/Nexus 参考目录未发现统一 LICENSE，不默认可自由复制。
- 本轮 MCP 配置、鉴权、Client 和文档未直接复制参考项目代码，只复用设计模式。
- 若未来复制任何片段，必须先确认许可证，并在此记录作者、来源路径、修改点和测试证据。

## 数据与安全

所有设备、工单、手册和地理数据均为合成 fixture；不包含真实 SN、地址、凭据、公司数据、图片、模型权重或现场产物。
