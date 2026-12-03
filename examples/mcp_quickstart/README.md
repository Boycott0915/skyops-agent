# MCP 官方风格入门示例

这个目录刻意不使用 SkyOps 的自定义注册、鉴权或数据库，先学习官方 SDK 的三个基本能力：

- `@mcp.tool()`：执行函数。
- `@mcp.resource()`：暴露只读数据。
- `@mcp.prompt()`：提供可复用 Prompt 模板。

## 运行

终端 1：

```bash
.venv/bin/python examples/mcp_quickstart/server.py
```

终端 2：

```bash
.venv/bin/python examples/mcp_quickstart/client.py
```

Client 使用真实 Streamable HTTP，完成 initialize、tools/list、resources/templates/list、prompts/list、tools/call、resources/read 和 prompts/get。

## 下一步

理解这个例子后，再阅读 `src/skyops/mcp/server.py`：它仍然使用同一个 FastMCP，只是额外增加原始参数严格校验、Scope、统一结果和工具白名单。不要把入门示例与生产加固混为一层。

## 来源

接口组织参考官方 MCP Python SDK **v1.30.0** Quickstart（MIT）：<https://github.com/modelcontextprotocol/python-sdk/tree/v1.30.0>。示例代码按本项目学习目标独立编写，官方 Quickstart 的 Tool/Resource/Prompt 结构得以保留。
