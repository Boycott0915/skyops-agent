import asyncio
import socket
import threading

import pytest
import uvicorn
from examples.mcp_quickstart.client import run
from examples.mcp_quickstart.server import mcp

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_official_style_tool_resource_prompt_round_trip() -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = int(sock.getsockname()[1])
    app = mcp.streamable_http_app()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        await asyncio.sleep(0.05)
    else:
        raise RuntimeError("quickstart server did not start")
    try:
        result = await run(f"http://127.0.0.1:{port}/mcp")
        assert result["tools"] == ["add"]
        assert result["tool_result"] == {"result": 5}
        assert result["resource_templates"] == ["skyops://guide/{topic}"]
        assert result["resource_text"] == "Tools execute functions."
        assert result["prompts"] == ["review_tool"]
        assert result["prompt_messages"] == 1
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        assert not thread.is_alive()
