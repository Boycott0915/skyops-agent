# Codex 复核后的修复与最终验证

> 日期：2026-12-03  
> 基线：`0d087c9`  
> 最终功能修复提交：`38a2fa0`（之后仅补充验证文档）

本记录覆盖 Codex 审查指出的四项收尾，不包含新业务扩展，也没有修改真实设备路径。

## 提交与修复

| 提交 | 修复 | 验证 |
|---|---|---|
| `b453259` | 将误被 `.gitignore` 的 `runtime/`、`data/` 规则排除的 5 个必要源码/fixture 纳入 Git；忽略规则本身保留 | 在空目录克隆该提交，成功导入 `build_graph` 并读取 `ast_pump_0001` |
| `1cf1174` | 修正 MCP 进程内状态、HTTP/LangGraph 双入口、恢复与 Client 生命周期的过时说明 | diff 仅 `PLAN.md`、`mcp/server.py`、`task_service.py`；Ruff/mypy 通过 |
| `978e838` | Outbox 允许领取租约已到期的 `DELIVERING`，保留行锁、owner 和 fence | A 消失后 B 接管，fence 递增；旧 A ACK 被拒，B 首次 ACK 成功、重复 ACK 为 false |
| `38a2fa0` | 独立 `/claim` 保留自提交；HTTP 执行由 TaskService 统一提交 Grant、任务状态和事件 | 在 Grant flush 后注入异常，回滚后任务仍待批、Grant/执行事件均不存在；同批准重试成功且各只有一条 |

## 最终实测

```text
干净克隆：
  clean_HEAD=b453259
  build_graph
  ast_pump_0001

最终提交的干净克隆补充验证：
  build_graph / ast_pump_0001 导入成功
  69 passed, 60 deselected（全部非集成测试）

定向测试：
  Outbox 与审批：27 passed
  Outbox 租约/审批文件：12 passed（含新增两项回归）

全量静态检查：
  Ruff：通过
  Ruff format --check：104 files
  mypy：68 source files，无错误

真实依赖全量测试：
  129 passed，1 个上游 PendingDeprecationWarning

全新 PostgreSQL 17 容器系统评测：
  11 passed / 0 failed
  code_version=38a2fa0
  报告：docs/reports/step9-eval.json
```

## 当前准确语义

- 授权消费与 HTTP 任务状态在同一事务提交；真正需要外部投递时，仍应在事务提交后执行，并由接收方幂等和回执保证。
- Outbox 过期租约可被新 owner 接管，旧 fence 不能确认；这不等于外部系统恰好一次。
- LangGraph 教学图与 HTTP 任务执行仍是两个入口，本次没有强行合并。
- MCP 部分写工具仍是进程内协议样例，不能描述为 PostgreSQL 生产实现。
- 真实 Langfuse 服务、真实模型主链路、自动 MCP 重连、真实设备与训练均未验收。

## 给 Codex 的复核重点

1. 新提交克隆是否完整，不再依赖本地被忽略文件。
2. Outbox 的 `PENDING/RETRY` 与过期 `DELIVERING` 候选条件是否保持互斥和围栏语义。
3. `commit=False` 只用于 TaskService 外层事务，独立 `/claim` 的默认提交是否保持不变。
4. 新回归是否真实验证“异常回滚后同一批准可重试”，而不是只验证异常被抛出。
5. 文档中的恢复、连接和持久化声明是否与实际证据一致。
