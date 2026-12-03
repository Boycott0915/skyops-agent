# Step 2 验证记录

> 日期：2026-12-03  
> 状态：**已完成**

## 已通过的检查

### 独立环境与依赖

- 未使用系统 `--break-system-packages`，在项目内使用 uv `0.13.12`。
- `uv venv --allow-existing .venv` 成功，Python `3.12.3`。
- `uv pip sync requirements.lock` 成功，随后 `uv pip install -e . --no-deps` 成功。
- `requirements.lock` 由 `uv pip compile pyproject.toml --extra dev` 生成，无本机绝对路径。
- `make install` 已重复执行验证，具有幂等性。

### 静态检查

执行 `make lint`：

```text
ruff check src tests scripts migrations: All checks passed
ruff format --check: 22 files already formatted
mypy src: Success: no issues found in 12 source files
```

### 单元测试

执行 `make test`：`5 passed, 1 deselected`。覆盖：

- 默认禁用外部模型和真实设备写入。
- `/health/live` 的响应和 Request ID。
- `/health/ready` 使用数据库探针。
- 依赖异常使用稳定错误码，不泄漏内部数据库细节。

### 真实容器依赖

Docker Desktop 的 WSL Integration 启用后：

```text
docker version: Client/Server 29.8.2, Docker Desktop 4.95.0
docker compose up -d --wait: Container skyops-agent-postgres-1 Healthy
make db-check: PostgreSQL connection: OK (PostgreSQL 17.12)
```

`make test-all`（带 `TEST_DATABASE_URL`）：**6 passed**。集成测试在真实 PostgreSQL 上验证：

- `/health/ready` 返回 `{"status": "ready", "database": "ok"}`。
- `alembic_version.version_num == 20261203_0001`。

### Alembic

- 新增基线迁移 `20261203_0001`，不含业务表。
- 已在真实数据库上验证 `upgrade head`、`downgrade base`、再次 `upgrade head`，版本记录可读写。
- 修复异步迁移环境：改为 `connection.run_sync` + `connection.begin()`，移除同步事务上下文和未 await 的 `commit()`。

### 应用启动

- 使用 Uvicorn 实际启动 `skyops.main:app`。
- `/health/live` 返回 HTTP 200。
- `/health/ready` 对真实 PostgreSQL 返回 HTTP 200。

## 本步修复的问题

1. 本机 `python3-venv` 缺失且系统 Python 受 PEP 668 管理，改用项目内 uv 隔离依赖。
2. GitHub 直连下载不稳定，改用可用的 PyPI 镜像完成安装。
3. FastAPI 的 `Depends` 改为 `Annotated`，消除 B008。
4. 显式设置 `asyncio_default_fixture_loop_scope=function`，消除弃用警告。
5. 区分 SQLAlchemy `postgresql+asyncpg://` 与 asyncpg 原生 `postgresql://` DSN。
6. 依赖锁定改为 `requirements.lock`，安装流程可重复执行。
7. 异步 Alembic 迁移事务错误：第一次尝试仍使用同步上下文，第二次尝试产生未 await 的协程；最终改为官方异步写法并通过真实升降级验证。
8. 迁移脚本纳入 Ruff 检查，并修复导入顺序与未使用导入。

## 环境说明

- Docker 只用于启动 PostgreSQL 等开发依赖；WSL Integration 仅把 Windows 的 Docker Desktop 暴露给 WSL 内的 `docker` 命令，不是项目的运行时要求。
- `.env` 由 `.env.example` 复制生成，已被 `.gitignore` 排除，不会提交。
- 集成测试在没有 `TEST_DATABASE_URL` 时会跳过；**跳过不计为验收通过**，本步完成依据的是真实运行结果。

## 结论

工程骨架、依赖锁定、静态检查、单元测试、真实 PostgreSQL 健康检查、迁移升降级和应用启动均已通过。**Step 2 验收完成，可以进入 Step 3。**
