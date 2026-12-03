# SkyOps Agent

可恢复、可审批、可观测的无人机巡检 Agent 后端。**Step 0—12 及 Codex 复核收尾已完成（129 项测试）**；主线是规范 MCP 工程，业务工具仅作确定性样例。

## 边界

- 新项目独立实现，参考项目和旧项目保持只读。
- 提供 LangGraph 可恢复运行、官方 MCP 工具层、OIDC/RBAC、审批 Grant、Outbox、OpenTelemetry 和真实协议测试。
- 仿真、录像回放和未来真实设备接入必须明确区分。
- 默认不启用外部模型和真实设备写入。

## 环境要求

- Python 3.12
- Docker + Docker Compose（真实 PostgreSQL 验证）
- WSL 用户需在 Docker Desktop 中启用对应发行版的 WSL integration

## 快速开始

```bash
cp .env.example .env
make install
make check
```

`make install` 使用 uv 和 `requirements.lock` 创建隔离环境；若系统没有 uv，可先执行 `python3 -m pip install --target .tools/python uv`，Makefile 会自动使用项目内的 `.tools/python/bin/uv`。依赖范围变化后先执行 `make lock` 更新锁文件，网络受限时可通过 `UV_INDEX_URL` 指定可用 PyPI 镜像。

其中 `make check` 会运行 Ruff、mypy 和不依赖外部服务的单元测试。

启动 PostgreSQL 并做真实依赖检查：

```bash
make docker-up
make db-check
# 或依次执行 make ready
```

启动应用：

```bash
make run
```

- `GET /health/live`：进程存活，不检查依赖。
- `GET /health/ready`：真实执行 `SELECT 1` 检查数据库。

### MCP 快速开始

```bash
make mcp-run
# 另一个终端：真实 initialize → tools/list → tools/call
make mcp-smoke
```

MCP 配置位于 `config/mcp.server.json`，包含 Server、Client、OIDC、工具白名单和观测配置，不在 JSON 中保存 Token。完整学习路径见 **[docs/mcp/README.md](docs/mcp/README.md)**；零基础先运行 `examples/mcp_quickstart/` 的官方风格 Tool/Resource/Prompt 示例。

## 常用命令

| 命令 | 用途 |
|---|---|
| `make install` | 使用锁文件创建/同步隔离环境 |
| `make lock` | 更新依赖锁文件 |
| `make format` | 自动格式化并修复部分 Ruff 问题 |
| `make lint` | Ruff + mypy |
| `make test` | 不依赖外部服务的测试 |
| `make test-all` | 包含真实依赖的集成测试 |
| `make eval` | 启动全新 PostgreSQL 容器并生成系统评测报告 |
| `make check` | 静态检查 + 单元测试 |
| `make docker-up` | 启动并等待 PostgreSQL 健康 |
| `make run` | 启动 FastAPI 应用 |
| `make mcp-run` | 按 `config/mcp.server.json` 启动 MCP Server |
| `make mcp-smoke` | 真实执行 MCP initialize/list/call 并关闭连接 |
| `make db-check` | 使用 asyncpg 实际连接数据库 |
| `make migrate` | 执行 Alembic 迁移 |
| `make docker-down` | 停止基础设施，默认保留数据卷 |

## 工程结构

```text
src/skyops/        应用包
  api/             FastAPI 接口与健康检查
  core/            配置、错误和日志
  db/              元数据与会话
  mcp/             MCP 配置、Server、Client、OIDC 与工具注册
config/mcp.server.json  非密 MCP 配置组
migrations/        Alembic 环境及版本
scripts/           环境检查工具
tests/
  unit/            无外部依赖测试
  integration/     真实容器依赖测试
docs/              架构、ADR、研究和验收记录
compose.yaml       PostgreSQL 基础依赖
PLAN.md            分阶段实施计划
SPEC.md            产品与技术基线
```

## 文档导航

- **[Codex 复核修复与最终验证](docs/research/codex-followup-verification.md)**：干净克隆、Outbox 接管和授权事务边界。
- **[参考教程与技术覆盖对照](docs/research/tutorial-technology-comparison.md)**：逐项说明一致、简化、替代和未覆盖的技术。
- **[MCP 搭建与学习指南](docs/mcp/README.md)**：配置、注册、Schema、生命周期、OIDC/Scope、Trace。
- [架构总览](docs/architecture/overview.md)：MCP 主线图与调用时序。
- [核心 Bad Case](docs/engineering/bad-cases.md)：真实问题与回归测试。
- [技术复盘](docs/engineering/retrospective.md)：取舍、负结果和工程债。
- [面试问答](docs/interview/mcp-backend-qna.md)：20 个主线问题。
- [简历证据映射](docs/resume-evidence.md)：每句文案对应代码与测试。
- **[已有基础与新增范围](docs/roadmap/prior-learning.md)**：Deep Research/黑马已学内容不重复，当前只学新增技术。
- [后训练精华待办](docs/roadmap/post-training.md)：仅后续路线，当前不启动训练。
- [安全说明](SECURITY.md) 与 [来源说明](NOTICE.md)。

## 当前限制

- 尚未接入真实无人机；部分 MCP 写入仍是进程内协议样例。OIDC 默认仅在本地开发关闭，真实联调使用 Keycloak。
- 本次未接入 YOLO/VLM、ByteTrack 或模型训练，不将录像/多模态列为已验收能力。
- Docker 不可用时不允许把集成测试跳过视为环境验收通过。
- 参考项目的历史指标和旧项目输出均不能作为本项目结果。
