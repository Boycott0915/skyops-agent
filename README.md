# SkyOps Agent

可恢复、可审批、可观测的无人机巡检 Agent 后端。当前已完成 **Step 10：设备 GraphRAG 与混合检索**。

## 边界

- 新项目独立实现，参考项目和旧项目保持只读。
- 当前只提供应用配置、错误模型、JSON 日志、数据库迁移框架及健康检查。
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
| `make db-check` | 使用 asyncpg 实际连接数据库 |
| `make migrate` | 执行 Alembic 迁移 |
| `make docker-down` | 停止基础设施，默认保留数据卷 |

## 工程结构

```text
src/skyops/        应用包
  api/             FastAPI 接口与健康检查
  core/            配置、错误和日志
  db/              元数据与会话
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

## 当前限制

- 尚未接入真实无人机；MCP 写入目前仅用于仿真与协议验证。OIDC 默认仅在本地开发关闭，真实联调使用 Keycloak。
- Docker 不可用时不允许把集成测试跳过视为环境验收通过。
- 参考项目的历史指标和旧项目输出均不能作为本项目结果。
