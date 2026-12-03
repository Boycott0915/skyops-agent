# Step 7 验证记录

> 日期：2026-12-03  
> 状态：**已完成**

## 交付物

| 模块 | 文件 | 技术点 |
|---|---|---|
| OIDC | `src/skyops/security/oidc.py` | RS256、issuer/audience/exp/iat/sub 强校验；公钥或远程 JWKS |
| RBAC | `src/skyops/security/rbac.py` | inspector/reviewer/operator/admin；Scope 映射；任务归属 |
| API 身份 | `src/skyops/api/deps.py`、`auth.py` | Bearer 依赖、whoami、稳定 401/403 |
| 审批/Grant | `src/skyops/services/approval_service.py` + 迁移 `0003` | 审批人与发起人分离、意图摘要、有效期、行锁、唯一约束、单次消费 |
| Outbox | `src/skyops/services/outbox_service.py` | 唯一业务键、`FOR UPDATE SKIP LOCKED`、租约、Fence、ACK/重试 |
| Keycloak | `compose.yaml` 的可选 `auth` profile + `docs/deploy/keycloak.md` | 本地真实 OIDC 联调入口；密码不入库 |

## 验证结果

```text
make lint: 通过（40 个源文件）
make test-all（真实 PostgreSQL）: 95 passed
  - OIDC/JWKS: 7 passed
  - 审批/Outbox 数据库集成: 10 passed
  - OIDC API + 任务权限: 7 passed
  - 其余测试全部保持通过
```

## 已验证的关键行为

- 错误签名、过期、错误 issuer/audience、缺必需 claims 均 401。
- 真实 HTTP JWKS 拉取可验证签名。
- 无 Token 401；跨用户任务访问 403；Reviewer 无创建任务权限。
- 发起人不能审批自己；旧审批在 route_version 改参后不能使用。
- Grant 只能领取一次，第二次返回 409；跨任务领取被拒绝。
- 首次执行停在 `WAITING_APPROVAL`，无审批再次执行不触发副作用。
- Outbox 同任务同目标只入队一次；活动租约阻止第二个 Worker；旧 owner/Fence 被拒绝；重复 ACK 为 no-op；失败可重试且 Fence 递增。

## 范围说明

- 本地开发可关闭 OIDC 以便纯单元测试；真实联调使用 Keycloak。测试中使用临时 RSA 密钥和真实 HTTP JWKS，不声称生产身份系统上线。
- `TaskService` 的自动批准占位已移除；执行必须带有效审批。
- Outbox 目标是模拟回调/后续适配器，不向真实上游或无人机发送网络指令。

## 结论

Step 7 验收完成，可以进入 Step 8：OpenTelemetry、Langfuse 与 Run Manifest。
