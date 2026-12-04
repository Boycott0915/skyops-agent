"""配置化 MCP Client：统一管理鉴权、超时、Trace 和资源生命周期。"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from mcp import ClientSession
from mcp import types as Types
from mcp.client.streamable_http import streamable_http_client
from opentelemetry import trace

from skyops.mcp.config import MCPConfig, load_mcp_config
from skyops.observability.otel import current_trace_headers, mark_error


class ConfiguredMCPClient:
    """把 HTTP Client、Streamable HTTP 传输和 ClientSession 放在同一生命周期。"""

    def __init__(
        self,
        config: MCPConfig | None = None,
        *,
        url: str | None = None,
        token: str | None = None,
        tracer: trace.Tracer | None = None,
    ) -> None:
        self.config = config or load_mcp_config()
        self.url = url or self.config.client.url
        self.token = token if token is not None else os.getenv(self.config.client.token_env)
        self.tracer = tracer or trace.get_tracer(self.config.observability.service_name)

    @asynccontextmanager
    async def session(self) -> AsyncIterator[ClientSession]:
        # traceparent 让服务端把这次 HTTP 请求接到同一个 Trace 上。
        headers = current_trace_headers() if self.config.client.trace_propagation else {}
        if self.token:
            # Token 来自环境变量或显式测试注入，不写进 JSON 配置。
            headers["Authorization"] = f"Bearer {self.token}"
        timeout = httpx.Timeout(
            self.config.client.read_timeout_seconds,
            connect=self.config.client.connect_timeout_seconds,
        )
        # 三种资源按“HTTP → 传输 → 协议会话”的顺序创建，退出时逆序关闭。
        async with (
            httpx.AsyncClient(headers=headers, timeout=timeout) as http_client,
            streamable_http_client(self.url, http_client=http_client) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            # 每次进入 session 都先完成 MCP initialize 握手。
            await session.initialize()
            # yield 把已初始化的会话交给 list_tools/call_tool 使用。
            yield session

    async def list_tools(self) -> Types.ListToolsResult:
        async with self.session() as session:
            return await session.list_tools()

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Types.CallToolResult:
        with self.tracer.start_as_current_span(
            "mcp.call", attributes={"mcp.tool.name": name}
        ) as span:
            try:
                async with self.session() as session:
                    result = await session.call_tool(name, arguments)
                # isError 只表示工具执行失败；NOT_FOUND 这类业务结果
                # 可能仍是 isError=False，不能在这里一律标成 Span 错误。
                if result.isError:
                    mark_error(span, "MCP tool returned an error")
                return result
            except Exception as exc:
                span.record_exception(exc)
                mark_error(span, type(exc).__name__)
                raise
