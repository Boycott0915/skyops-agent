# Step 6 验证记录

> 日期：2026-12-03  
> 状态：**已完成**

## 交付物

- `src/skyops/mcp/server.py`：官方 `mcp==1.30.0` SDK + FastMCP + Streamable HTTP。
- `StrictTool`：在 SDK 的函数签名模型过滤参数之前，先用 Pydantic 校验原始参数。
- 严格 Schema：每个工具由单一 Pydantic 模型生成 `inputSchema`，`additionalProperties=false`。
- 统一结果信封：`schema_version/tool/tool_version/run_id/data/error/audit`。
- 真实服务器：Uvicorn + 真实 TCP 端口；真实 MCP Client 完成初始化、发现、调用与关闭。
- 服务使用 `json_response=True + stateless_http=True`，属于标准 Streamable HTTP 的 JSON 响应形态。

## 工具覆盖

| 类别 | 工具 |
|---|---|
| 资产 | `asset.get`、`asset.search`、`telemetry.get` |
| 知识 | `manual.search` |
| 工单 | `workorder.search`、`workorder.create` |
| 航线 | `route.plan`、`route.validate` |
| 任务 | `mission.submit`、`mission.simulate`、`receipt.get` |

## 验证结果

```text
make lint: 通过（32 个源文件）
make test-all（真实 PostgreSQL）: 71 passed
  - test_mcp_protocol.py: 14 passed
```

14 个协议测试覆盖：

1. 真实 `initialize` 和 `tools/list`，11 个工具及严格 Schema。
2. 结构化结果、版本和请求/结果摘要。
3. 未知工具被 `isError=true` 拒绝。
4. 额外参数被拦截为工具错误，不再被 SDK 静默吞掉。
5. 业务 `NOT_FOUND` 与工具错误明确区分。
6. 无 Grant 的写操作 fail-closed。
7. 相同写请求具有稳定的审计摘要。
8. 所有工具均返回耗时与结果摘要。
9. 航线生成与确定性校验，版本不符会拒绝。
10. 未知资产航线失败。
11. 工单幂等重放返回同一 ID；同键不同载荷冲突。
12. 仿真完成且可读取实际回执。
13. 仿真 `OUTCOME_UNKNOWN` 不得标记成功。
14. 合成遥测读取。

## 本步解决的框架问题

1. **FastMCP 自动命名**：函数名下划线与目标点号不一致，统一显式注册工具名。
2. **Schema 与参数校验不是一回事**：只改 `Tool.parameters` 并不会阻止 SDK 丢字段，故新增 `StrictTool.run()` 在原始参数进入签名模型前校验。
3. **异步 fixture 与 anyio cancel scope**：MCP Client 若在异步 fixture 中进入/退出任务组，会在 teardown 报跨任务错误。改为在测试函数同一 task 中创建/关闭会话；服务器独立线程管理。
4. **SSE 后台写入清理**：采用 JSON response + stateless HTTP，避免每个请求后遗留 SSE writer；不是绕过协议，真实 MCP Client 验证仍通过。
5. **SDK 别名更新**：使用新版 `streamable_http_client`，消除旧别名弃用提示。

## 明确边界

- 航线算法版本目前为 `fixture.v1`，只证明“候选版本、校验、拒绝”流程；A*/OR-Tools 在 Step 11。
- `route.plan`、`workorder.create`、回执等当时使用进程内存储。**最终复核：部分 MCP 写入样例仍保留进程内实现，并未全部迁移到 PostgreSQL**；数据库审批/Outbox 在独立 API 服务中验证。
- `run_id` 允许为 `null`；最终验证的是标准 Trace Context 传播，并未实现工具级 Run ID 自动注入。
- 仿真器只操作内存状态，无真实设备或网络写入。

## 结论

MCP 工具契约已全部实现并通过真实客户端协议测试，Step 6 验收完成。下一步为 Step 7：OIDC/RBAC、审批 Grant 与可靠副作用。
