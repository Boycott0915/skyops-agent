# 本地 OIDC / Keycloak 配置

项目使用标准 OIDC + JWKS，不把身份验证写成自造 Token 逻辑。

## 启动

```bash
export KEYCLOAK_ADMIN_PASSWORD='选择一个仅用于本机的密码'
make auth-up
```

该密码只存在当前 shell 和本地 Docker 环境中，不写入仓库。

## Realm 配置

1. 打开 `http://localhost:8080`，进入管理控制台。
2. 创建 Realm：`skyops`。
3. 创建 Client：`skyops-api`，Audience 与 `.env` 的 `OIDC_AUDIENCE` 一致。
4. 创建 Realm Roles：`inspector`、`reviewer`、`operator`、`admin`。
5. 创建本机演示用户并分配角色；发起人、审批人必须是不同 subject。
6. 将 JWKS 地址设置为：

```text
http://localhost:8080/realms/skyops/protocol/openid-connect/certs
```

7. 启用 `OIDC_REQUIRED=true`。

## 验证规则

- 只接受 RS256。
- 强制校验 `sub`、`iat`、`exp`、`iss`、`aud`。
- Keycloak 的 `realm_access.roles` 会映射到 RBAC Scope。
- `scope`/`scp` 也可携带更细粒度权限。
- 高危操作除 Scope 外仍需一次性 Approval Grant。

## 测试边界

CI/本地协议测试使用临时 RSA 密钥和真实 HTTP JWKS 服务，不需要真实 Keycloak 账号。Keycloak 容器是可选的真实身份联调环境，不把“测试 JWKS 通过”写成“生产身份系统已上线”。
