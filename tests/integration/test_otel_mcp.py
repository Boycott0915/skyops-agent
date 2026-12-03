import socket
import threading
import time

import pytest
import uvicorn
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind

from skyops.mcp.server import build_mcp_server
from skyops.observability.mcp_client import ObservedMCPClient
from skyops.observability.otel import build_provider, instrument_asgi

pytestmark = pytest.mark.integration


@pytest.fixture
def traced_mcp_url():
    exporter = InMemorySpanExporter()
    provider = build_provider(service_name="skyops-test", exporter=exporter)
    app = instrument_asgi(build_mcp_server(name="skyops-trace").streamable_http_app(), provider)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{port}/mcp", provider, exporter
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        assert not thread.is_alive()


@pytest.mark.asyncio
async def test_trace_propagates_from_mcp_client_to_server(traced_mcp_url) -> None:
    url, provider, exporter = traced_mcp_url
    tracer = provider.get_tracer("test")
    client = ObservedMCPClient(url, tracer=tracer)
    with tracer.start_as_current_span("test.root") as root:
        result = await client.call_tool("asset.get", {"asset_id": "ast_pump_0001"})
        assert result.isError is False
        error = await client.call_tool("asset.unknown", {})
        assert error.isError is True
        root_id = root.get_span_context().trace_id

    spans = exporter.get_finished_spans()
    client_spans = [s for s in spans if s.name == "mcp.call"]
    server_spans = [s for s in spans if s.kind == SpanKind.SERVER]
    assert len(client_spans) == 2
    assert server_spans, "ASGI server span must be exported"
    assert all(s.context.trace_id == root_id for s in server_spans)
    assert client_spans[1].status.is_ok is False
