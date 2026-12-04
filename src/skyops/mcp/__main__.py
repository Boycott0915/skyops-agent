"""配置驱动的 MCP Server 启动入口：``python -m skyops.mcp``。"""

from skyops.mcp.server import build_mcp_server  # 导入“组装 MCP Server”的函数

server = build_mcp_server()  # 读取配置、创建 Server，并注册工具
server.run(transport="streamable-http")  # 通过 Streamable HTTP 接待 Client 请求。
