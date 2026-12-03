# Step 4 验证记录

> 日期：2026-12-03  
> 状态：**已完成**

## 交付物

| 层 | 文件 | 技术要点 |
|---|---|---|
| 持久化 | `src/skyops/db/models.py`、迁移 `0002` | `tasks`/`task_events`/`evidence_items`/`idempotency_records`；`(task_id, seq)` 唯一约束；JSONB 事件负载 |
| 任务服务 | `src/skyops/services/task_service.py` | 状态机驱动；状态与事件同事务；从事件重放校验持久化状态；`OUTCOME_UNKNOWN`→`MANUAL_REVIEW` |
| API | `src/skyops/api/tasks.py` | 创建(201)/幂等重放(200)/冲突(409)/查询/事件/取消/执行 |
| 架构守卫 | `tests/unit/test_architecture_guard.py` | AST 扫描禁止 drone SDK；`simulation` 包禁止任何网络模块 |

## 验证结果

```text
make lint: ruff + format + mypy 通过（27 个源文件）
make test-all（真实 PostgreSQL）: 51 passed
  - test_task_loop.py: 7 passed（集成）
  - test_architecture_guard.py: 3 passed
  - 其余 Step 2/3 测试保持通过
alembic upgrade 0001 -> 0002 通过
```

## 已验证的闭环行为

1. **正常路径**：`POST /api/tasks` → `POST /execute` → `SUCCEEDED`，含证据 ID 与 `verified=true`。
2. **故障不假成功**：注入 `drop_next_command` → 状态 `MANUAL_REVIEW`，`verified=false`，绝不返回 `SUCCEEDED`。
3. **幂等创建**：同键同载荷返回同一 `task_id`（第二次 200）；同键不同载荷返回 409 `CONFLICT`。
4. **取消后封闭**：`CANCELLED` 为终态，再执行返回 409。
5. **入口校验**：未知资产在创建时即被 422 拒绝。
6. **事件有序可读**：`seq` 单调递增，含 `task_created`/`state_changed`/`evidence_recorded`。
7. **持久化状态自洽**：每次执行前从事件历史重放状态机，若与 DB 状态/版本不一致则 500，防止“状态被直接改库”。

## 本步修复的真实问题

- **异步懒加载 `MissingGreenlet`**：新建 `TaskRecord` 和 API 层访问 `record.events` 触发隐式同步 IO。修复：显式 `events=[]` 初始化 + `selectinload`。这是 SQLAlchemy async 的常见坑，后续所有仓储层都要遵循“显式加载关系”原则。
- 迁移版本断言从 `0001` 更新为 `0002`。

## 范围说明

- 审批在本步为确定性占位（自动批准 + 自动领取 Grant），用于打通链路；Step 7 引入真实审批人与 OIDC。
- 执行为进程内同步调用仿真器；Step 5 改为 LangGraph 图并支持中断恢复。
- 证据来自仿真器 `capture`，`content_sha256` 为确定性哈希，不代表真实图像。

## 真实设备边界

`test_architecture_guard.py` 通过 AST 扫描确保：`simulation` 包无任何网络模块；整个 `skyops` 包无 drone SDK 导入；`REAL_DEVICE_WRITE_ENABLED` 默认 `False`。接真实硬件必须先改测试并过评审。

## 结论

Step 4 验收完成，可以进入 Step 5：LangGraph 状态图、PostgreSQL Checkpointer 与人工中断。
