# Step 3 验证记录

> 日期：2026-12-03  
> 状态：**已完成**

## 交付物

| 模块 | 文件 | 技术要点 |
|---|---|---|
| 确定性仿真器 | `src/skyops/simulation/simulator.py` | 无随机/无 I/O，`tick` 为唯一时钟；快照/恢复；命令 ID 幂等重放；回执去重 |
| 故障注入 | `src/skyops/simulation/faults.py` | 丢弃命令→`OUTCOME_UNKNOWN`、延迟回执、重复回执、设备拒绝 |
| 任务状态机 | `src/skyops/domain/state_machine.py` | 迁移表为数据；乐观并发版本；不可变历史；终态封闭；历史重放恢复 |
| 执行 Grant | `src/skyops/domain/grants.py` | 绑定审批+意图摘要+Mission；一次性消费；过期/改参/换任务均 fail-closed |
| ID 生成 | `src/skyops/domain/ids.py` | 前缀+时间序+随机后缀 |
| 合成数据 | `src/skyops/demo/` | 包内 JSON fixture，全部为虚构 ID，带缓存加载器 |

## 验证结果

```text
make lint: ruff + format + mypy 全部通过（23 个源文件）
make test-all（真实 PostgreSQL）: 41 passed
  - test_simulator.py: 14 passed
  - test_state_machine.py: 11 passed
  - test_grants.py: 7 passed
  - test_fixtures.py: 3 passed
  - 其余 Step 2 测试保持通过
```

## 已验证的关键技术性质

1. **确定性**：相同动作序列产生字节级相同的快照 JSON 与事件序列。
2. **可恢复**：`restore(snapshot)` 后继续执行得到与未中断时相同的结果。
3. **结果未知不等于失败**：被丢弃的命令不改变状态，`reconcile` 返回 `NOT_APPLIED`，调用方不会盲目重试。
4. **回执幂等**：重复回执只应用一次并记录审计事件；延迟回执期间状态已变但回执未到，调用方不得据此判失败。
5. **状态机合法性**：非法边、终态迁移、版本不匹配均被拒绝且不留下半成品记录。
6. **历史可重放**：`restore` 重新校验每条迁移，伪造的跳跃历史会被拒绝。
7. **Grant 一次性**：审批后改参、换 Mission、过期、二次领取都以稳定错误码 fail-closed。

## 本步修正的设计问题

- 低电量判定顺序：起飞后电量扣除与阈值检查需与状态前置检查顺序一致。
- 被丢弃命令不应记入“已知命令”，否则 `reconcile` 会误报 `APPLIED`。
- `INTAKE → CANCELLED` 不是合法边，必须经过 `CANCELLING`（与运行时文档一致）。
- 测试目标点需避开禁飞区，否则被 NFZ 正确拦截。

## 范围说明

按用户要求，本步聚焦技术性质而非业务数值：电量模型刻意简化为“仅检查出航段”，禁飞区为两个矩形，飞行参数无物理意义。这些足以支撑后续的幂等/恢复/审批测试，不作为真实飞行依据。

## 结论

Step 3 验收完成，可以进入 Step 4：最小纵向业务闭环（FastAPI 任务接口 + 仿真执行 + 最终状态核验）。
