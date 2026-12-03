"""Configuration-driven MCP server entry point: ``python -m skyops.mcp``."""

from skyops.mcp.server import build_mcp_server

server = build_mcp_server()
server.run(transport="streamable-http")
