# Step 1 范围与一致性复核

> 日期：2026-12-03

## 交付物检查

- [x] `SPEC.md`：一期目标、非目标、用户故事、功能/非功能需求、边界和完成条件。
- [x] `docs/architecture/runtime.md`：组件边界、任务状态图、迁移规则、恢复与结果未知语义。
- [x] `docs/architecture/data-model.md`：核心实体、约束、ERD、状态枚举、事务边界与隐私规则。
- [x] `docs/architecture/mcp-contract.md`：Streamable HTTP、Server/Tool 划分、Schema、权限、写工具和协议测试矩阵。
- [x] `docs/adr/README.md`：LangGraph、MCP、单体、仿真、观测、OIDC、PostgreSQL 与复用策略决策。
- [x] `docs/research/reuse-matrix.md`：各参考项目的复用/改造/仅参考/不采用范围。
- [x] `docs/research/code-inventory.md`：Step 0 的实际代码证据。

## 自动检查

已使用脚本验证：所有必需文件存在且非空，SPEC 中的本地文档链接全部有效，`INTAKE`、`WAITING_APPROVAL`、`OUTCOME_UNKNOWN`、`Streamable HTTP`、`Grant`、`Run Manifest` 等核心约束在文档集合中均有定义。检查通过。

## 关键冲突及处理

1. **DevSupport 的会话持久化不等于任务恢复**：已明确使用 LangGraph Checkpointer + 业务数据库，不以 `graph.compile()` 或内存状态代替。
2. **TraceOps/Nexus 的 MCP 形态不同**：一期统一使用官方 SDK + Streamable HTTP，并要求真实协议互操作测试。
3. **Nexus 过大**：只参考 Grant、Outbox、恢复和验证思路；Temporal、OPA、多语言控制面暂不采用。
4. **模型与最终状态可能不一致**：所有执行记录由代码台账产生，最终结果由独立 Verifier 判定。
5. **当前无真实设备**：MVP 只使用 Simulator；真实 MQTT 写入默认禁用，不将仿真包装成生产飞行。
6. **组件过多导致失控**：一期不引入 Neo4j/PostGIS/训练/K8s，GraphRAG、航线和算法分别留到后续阶段。
7. **参考代码授权与自研边界**：默认独立实现并记录来源，受限源码不进入公开产物。
8. **身份方案明确**：一期选择本地 Keycloak，校验 OIDC JWT，再在业务层实施 RBAC 和一次性 Grant。

## 遗留问题

无阻塞 Step 1 的未决冲突。Docker/Node/uv/Ruby 的本机限制已在 Step 0 记录，留待对应实现步骤解决，不影响本设计基线成立。

**结论：Step 1 验收通过，可以进入 Step 2 的独立工程骨架建设。**
