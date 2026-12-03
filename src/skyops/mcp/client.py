"""Configured MCP client with explicit HTTP/session lifecycle and tracing."""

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
    """Own the HTTP client, transport streams and ClientSession as one lifecycle."""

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
        headers = current_trace_headers() if self.config.client.trace_propagation else {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        timeout = httpx.Timeout(
            self.config.client.read_timeout_seconds,
            connect=self.config.client.connect_timeout_seconds,
        )
        async with (
            httpx.AsyncClient(headers=headers, timeout=timeout) as http_client,
            streamable_http_client(self.url, http_client=http_client) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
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
                if result.isError:
                    mark_error(span, "MCP tool returned an error")
                return result
            except Exception as exc:
                span.record_exception(exc)
                mark_error(span, type(exc).__name__)
                raise
