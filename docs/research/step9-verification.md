# Step 9 验证记录

> 日期：2026-12-03  
> 状态：**已完成**

## 交付物

- `eval/dataset.json`：11 个正常、异常、安全、恢复相关和并发场景。
- `eval/run.py`：Testcontainers 全新 PostgreSQL、全量迁移、OIDC 身份、场景执行、报告与失败退出。
- `docs/reports/step9-eval.json`：本次真实结果，含环境、代码版本、分场景结果和耗时。
- `docs/evaluation.md`：复跑方式、范围和限制。
- `Makefile`：`make eval` 入口。

## 实测结果

```text
make lint: 通过
make test-all（真实 PostgreSQL）: 104 passed
make eval: 11/11 场景通过，failed=0
```

报告耗时字段为当次实际观测值，不作为性能承诺。未使用付费模型、真实无人机或公司数据。

## 本步修复的系统问题

1. **幂等创建竞态**：唯一键冲突可能由 autoflush 在 commit 前触发。异常处理现覆盖整个创建事务；并发创建返回同一任务。
2. **OIDC 配置缓存**：应用导入时缓存配置，评测器后设环境变量不会自动生效；现显式刷新 `get_settings`。
3. **并发断言误报**：错误比较响应数与唯一 ID 数；改为“所有响应成功 + 唯一任务数为 1”。
4. **Testcontainers 弃用入口**：切换到 `testcontainers.community.postgres`。

## 结论

一期已具备可复跑的发布候选：完整业务闭环、OIDC/RBAC、Grant、MCP、Outbox、观测和全新容器评测。Step 9 验收完成，进入 Step 10 的设备 GraphRAG 扩展。
