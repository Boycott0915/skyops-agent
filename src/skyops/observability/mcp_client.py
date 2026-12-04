"""带 W3C Trace Context 传播的真实 HTTP MCP Client。"""

from __future__ import annotations

from typing import Any

import httpx
from mcp import ClientSession
from mcp import types as Types
from mcp.client.streamable_http import streamable_http_client
from opentelemetry import trace

from skyops.observability.otel import current_trace_headers, mark_error


class ObservedMCPClient:
    def __init__(self, url: str, tracer: trace.Tracer | None = None) -> None:
        self.url = url
        self.tracer = tracer or trace.get_tracer("skyops.mcp")

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Types.CallToolResult:
        with self.tracer.start_as_current_span(
            "mcp.call", attributes={"mcp.tool.name": name}
        ) as span:
            try:
                # 创建传输时注入当前 traceparent，接收方的 ASGI 中间件
                # 才能继续同一条 Trace。
                async with (
                    httpx.AsyncClient(headers=current_trace_headers()) as http_client,
                    streamable_http_client(self.url, http_client=http_client) as (
                        read,
                        write,
                        _,
                    ),
                    ClientSession(read, write) as session,
                ):
                    await session.initialize()
                    result = await session.call_tool(name, arguments)
                if result.isError:
                    mark_error(span, "MCP tool returned an error")
                return result
            except Exception as exc:
                span.record_exception(exc)
                mark_error(span, type(exc).__name__)
                raise
