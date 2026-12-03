# 安全说明

## 默认安全姿态

- `REAL_DEVICE_WRITE_ENABLED=false`；没有真实无人机 SDK 或设备网络 I/O。
- OIDC/MCP 鉴权默认关闭仅用于本地开发；生产部署必须开启。
- MCP Token 只从 `SKYOPS_MCP_TOKEN` 读取，配置 JSON 不保存 Token。
- 测试 RSA 私钥只存在测试进程内，仓库不保存真实私钥。
- Langfuse 默认关闭原始 Prompt 采集；日志与 Manifest 使用摘要/脱敏。

## 部署检查

1. 配置可信 OIDC issuer、audience 和 HTTPS JWKS。
2. MCP 设置 `SKYOPS_MCP_AUTH_ENABLED=true`，在 ingress 开启 TLS。
3. 使用最小角色与工具白名单，不给普通用户 `*` Scope。
4. 写工具继续要求有效 Grant 和幂等键，不能仅靠 Bearer Token。
5. 数据库、Keycloak、Langfuse 和 Collector 使用独立凭据并轮换。
6. 对 body、session、工具参数和队列设置上限。
7. 不把 `.env`、Token、真实设备配置或现场日志提交到 Git。

## 当前边界

本项目是自主预研/仿真验证，不是飞行控制系统，也未经过生产安全认证。任何真实设备接入都需要独立的安全评审、合规审批、网络和物理隔离，不得直接复用仿真写路径。
