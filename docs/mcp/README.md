# MCP 搭建与学习指南

本项目的重点不是设备或订单业务，而是一个可复用的 MCP 工程模板：**配置 → Server → Tool 注册 → 严格 Schema → Client 生命周期 → 鉴权 → Trace → 协议测试**。

## 1. 先跑官方风格入门示例

项目锁定 **MCP Python SDK v1.30.0**。官方最新 main/v2 已提供不同的高层 API，不要把两套示例混用；对应文档是 <https://py.sdk.modelcontextprotocol.io/v1/>。

先运行 `examples/mcp_quickstart/`：它用官方 `@mcp.tool()`、`@mcp.resource()`、`@mcp.prompt()` 和 `ClientSession`，展示 Tools、Resources、Prompts 的最小真实网络闭环。入门示例不包含数据库、鉴权或自定义注册。

```bash
.venv/bin/python examples/mcp_quickstart/server.py
# 另一个终端
.venv/bin/python examples/mcp_quickstart/client.py
```

理解后再进入下面的 SkyOps 加固实现。

## 2. 目录与职责

```text
config/mcp.server.json             非密配置组
src/skyops/mcp/config.py           Pydantic 配置模型与加载器
src/skyops/mcp/server.py           FastMCP Server、Tool 注册、严格 Schema、统一结果
src/skyops/mcp/auth.py             官方 TokenVerifier 适配器
src/skyops/mcp/client.py           配置化 Client 与资源生命周期
src/skyops/mcp/__main__.py         python -m skyops.mcp 启动入口
scripts/mcp_smoke.py               真实 initialize/list/call 示例
tests/integration/test_mcp_*.py    真实网络协议、鉴权与 Trace 测试
```

参考项目复用的是工具注册表、统一错误/审计入口和工具白名单思想；MCP 传输、会话和鉴权使用官方 SDK，没有复制其业务代码。

## 3. 规范配置组

`config/mcp.server.json` 分为四组：

| 配置组 | 作用 |
|---|---|
| `server` | host、port、`/mcp` path、Streamable HTTP、body/session 限制 |
| `client` | URL、连接/读取超时、Token 环境变量名、Trace 开关 |
| `auth` | OIDC issuer、audience、JWKS、Resource URL、传输级 Scope |
| `observability` | 服务名与观测开关 |

`enabled_tools` 是工具白名单；`null` 表示注册全部已声明工具，数组表示只注册列出的工具。

**Token、私钥、Langfuse 密钥不写 JSON。** Client 只从 `SKYOPS_MCP_TOKEN` 读取 Token；本地测试公钥从 `OIDC_PUBLIC_KEY_PEM` 读取。

加载器使用 `extra="forbid"`，配置写错字段会直接失败，不会静默忽略：

```python
from skyops.mcp.config import load_mcp_config

config = load_mcp_config()
print(config.client.url)
```

可通过 `SKYOPS_MCP_CONFIG=/path/to/mcp.json` 指定另一份配置。

## 4. 启动 Server 与真实 Client

```bash
make install
make mcp-run
# 另一个终端
make mcp-smoke
```

也可以直接运行：

```bash
.venv/bin/python -m skyops.mcp
.venv/bin/python scripts/mcp_smoke.py --url http://127.0.0.1:8001/mcp
```

Smoke 不是进程内函数调用，而是真正执行：

```text
HTTP connection
  → MCP initialize
  → tools/list
  → tools/call(asset.get)
  → 关闭 ClientSession / transport / HTTP client
```

## 5. 工具注册与严格 Schema

每个工具有四部分：普通 Python 函数、输入 Model、描述、Scope。

```python
class AssetGetIn(_StrictModel):
    asset_id: str = Field(min_length=1, max_length=64)


def asset_get(asset_id: str) -> dict[str, Any]:
    ...
```

`_StrictModel` 使用 `ConfigDict(extra="forbid")`，所以 JSON Schema 含 `additionalProperties: false`。长度、枚举、数值范围和数组大小也集中在 Model 中声明。

注册时只有几步：

1. `Tool.from_function()` 创建官方 SDK Tool。
2. 用 Pydantic Model 生成参数 Schema。
3. 包装成 `StrictTool`。
4. 写入 FastMCP ToolManager。

为什么还需要 `StrictTool.run()`？FastMCP 的函数签名模型可能先丢弃额外字段，因此必须在调用函数前校验**原始 arguments**。统一顺序是：

```text
原始参数严格校验 → Tool Scope 校验 → 执行业务函数 → 统一结果信封
```

新增工具不需要复制权限和参数检查代码，只需在注册表增加一项。

> 当前 SDK 没有直接注册既有 Tool 对象的公开 API，因此 `_tool_manager._tools` 是明确标注的私有适配点。升级 SDK 时应优先运行协议测试，并在有公开 API 后替换它。

## 6. Client/Server 生命周期

`ConfiguredMCPClient.session()` 用一个 `async with` 管理三层资源：

```python
async with (
    httpx.AsyncClient(...) as http_client,
    streamable_http_client(url, http_client=http_client) as (read, write, _),
    ClientSession(read, write) as session,
):
    await session.initialize()
    yield session
```

离开上下文后三层资源都会关闭。不要把 async generator fixture 跨 pytest 测试任务使用，否则容易遇到 AnyIO cancel-scope 错误；集成测试在每个测试函数内进入/退出 session。

本项目选择 `json_response=True + stateless_http=True`。它仍然是 **Streamable HTTP**，不是旧 SSE transport；该组合适合无状态工具调用和干净测试关闭。

## 7. OIDC 与工具 Scope

Server 使用官方两个扩展点：

- `TokenVerifier`：把 RS256 JWT 校验结果转换为 MCP `AccessToken`。
- `AuthSettings`：声明 issuer、resource server 和传输级 required scopes。

然后在 `StrictTool` 中检查每个工具的 Scope：

```text
无 Token / 错误 Token / 过期 Token → HTTP 401
合法 Token，但缺少工具 Scope       → tools/call 返回 insufficient_scope
Scope 正确，但 Grant 不存在         → 业务结果 GRANT_NOT_FOUND
```

例如 Inspector 可调用 `asset.get`，Reviewer 能初始化并列工具，但不能调用该工具。写工具还要再经过 Grant/幂等检查，**Scope 通过不等于业务写入被批准**。

本地开启鉴权：

```bash
# .env 中配置 OIDC_JWKS_URL；不要提交测试私钥。
SKYOPS_MCP_AUTH_ENABLED=true make mcp-run
# Client Token 只注入当前进程环境。
SKYOPS_MCP_TOKEN='<access-token>' make mcp-smoke
```

生产环境还应在入口启用 TLS、限制 issuer/audience、使用远程 JWKS，并按部署情况启用 RFC 8707 resource 校验。

## 8. 可观测性

- Client 在 `mcp.call` Span 中调用工具。
- HTTP Header 注入 W3C `traceparent`。
- Server ASGI 插桩继续同一 Trace。
- 工具结果只保留耗时和请求/结果摘要，不默认记录敏感参数。
- Langfuse 用于模型调用摘要，不应把每个 MCP 请求误当成模型调用。

真实验证：

```bash
.venv/bin/pytest tests/integration/test_otel_mcp.py -q
```

测试会断言 Client Span 与 Server Span 的 Trace ID 相同。

## 9. 必跑测试

```bash
# 官方风格 Tool/Resource/Prompt 入门（真实网络）
.venv/bin/pytest tests/integration/test_mcp_quickstart.py -q

# 配置、白名单、Schema
.venv/bin/pytest tests/unit/test_mcp_config.py -q

# initialize/list/call、严格参数、统一错误、幂等
.venv/bin/pytest tests/integration/test_mcp_protocol.py -q

# 401、合法身份、Scope 不足、Grant 与 Scope 的顺序
.venv/bin/pytest tests/integration/test_mcp_auth.py -q

# Trace Context 传播
.venv/bin/pytest tests/integration/test_otel_mcp.py -q
```

学习时建议按这个顺序阅读：`config/mcp.server.json` → `mcp/server.py` → `mcp/client.py` → `mcp/auth.py` → 三组集成测试。
