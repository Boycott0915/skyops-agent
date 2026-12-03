# Step 5 验证记录

> 日期：2026-12-03  
> 状态：**已完成**

## 交付物

| 文件 | 技术要点 |
|---|---|
| `src/skyops/runtime/graph.py` | 7 节点状态图；`Annotated[list, reducer]` 追加语义；`interrupt()` 中断；`Command(resume=...)` 恢复；条件边 |
| `src/skyops/runtime/state.py` | 状态类型导出层 |
| 依赖 | `langgraph==1.1.10`、`langgraph-checkpoint-postgres`、`psycopg[binary]` |

## 验证结果

```text
make lint: 通过（30 个源文件）
make test-all（真实 PostgreSQL）: 57 passed
  - test_runtime_graph.py: 6 passed
    1. 中断在 WAITING_APPROVAL 并持久化 checkpoint
    2. APPROVE 恢复后 execute 恰好执行 1 次，collect_evidence 不重跑
    3. REJECT 恢复后进入 MANUAL_REVIEW，execute 完全不执行
    4. 跨图实例恢复（模拟 Worker 重启）
    5. 完成后重复 resume 不再执行任何节点
    6. 历史记录每个 superstep
```

## 本步确认的 LangGraph 技术细节

1. **中断信号**：`interrupt()` 触发时，`stream_mode="updates"` 发出的 key 是 `__interrupt__`，不是所在节点名。`aget_state().next` 才返回 `("approval_gate",)`。
2. **恢复语义**：`Command(resume=value)` 让 `interrupt()` 调用返回 `value`，节点从中断点继续，之前的节点不重跑。
3. **Reducer**：`Annotated[list[str], _append]` 让多节点写入同一字段时追加而非覆盖。
4. **Checkpoint 生命周期**：`AsyncPostgresSaver.from_conn_string()` 是异步上下文管理器，需先 `setup()` 建表。
5. **类型签名**：`BaseCheckpointSaver` 在 1.1.x 只接受 1 个类型参数；`CompiledStateGraph` 需要 4 个。
6. **StrEnum vs Literal**：`ApprovalDecision` 需用 `StrEnum` 才能以 `ApprovalDecision.APPROVE` 访问且序列化为字符串。

## 副作用不重复的验证方式

`execute` 节点写入 `side_effects=["execute"]`，测试统计 stream 中 `execute` 节点出现次数。在中断→恢复→完成→再恢复的完整周期内，该计数始终为 1。

## 本步修复的问题

- `TypedDict` 实例是 dict，测试误用 `.__dict__`
- `Literal` 类型别名不能当枚举访问
- `__interrupt__` 与节点名的区别
- 历史首个快照是原始输入，没有 `phase` 字段

## 已知遗留

- LangGraph 1.1.x 在导入时发出 `LangChainPendingDeprecationWarning`（`allowed_objects` 默认值将变）。该 warning 在 pytest 插件加载阶段触发，`filterwarnings` 与 `conftest` 均早于不了它。属上游问题，不影响功能，待升级后移除。
- Step 4 的同步 `TaskService.execute` 与 Step 5 的图并存。Step 7 统一：API 只走图，`TaskService` 退化为仓储层。

## 结论

Step 5 验收完成，可以进入 Step 6：MCP Streamable HTTP 工具体系与协议级测试。
