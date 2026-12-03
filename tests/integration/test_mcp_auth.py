import socket
import threading
import time
from collections.abc import Iterator

import httpx
import pytest
import uvicorn

from skyops.core.config import get_settings
from skyops.mcp.client import ConfiguredMCPClient
from skyops.mcp.config import MCPConfig, load_mcp_config
from skyops.mcp.server import build_mcp_server
from tests.auth_helpers import PUBLIC_PEM, auth_headers

pytestmark = pytest.mark.integration


@pytest.fixture
def secured_mcp(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, MCPConfig]]:
    monkeypatch.setenv("OIDC_PUBLIC_KEY_PEM", PUBLIC_PEM)
    get_settings.cache_clear()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = int(sock.getsockname()[1])
    url = f"http://127.0.0.1:{port}/mcp"
    payload = load_mcp_config().model_dump()
    payload["auth"].update(
        enabled=True,
        issuer="https://issuer.test",
        audience="skyops-api",
        jwks_url=None,
        resource_url=url,
    )
    payload["client"]["url"] = url
    config = MCPConfig.model_validate(payload)
    app = build_mcp_server(config=config).streamable_http_app()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    else:
        raise RuntimeError("secured MCP server did not start")
    try:
        yield url, config
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        assert not thread.is_alive()
        get_settings.cache_clear()


def _token(role: str, subject: str) -> str:
    return auth_headers(role, subject)["Authorization"].removeprefix("Bearer ")


@pytest.mark.asyncio
async def test_missing_and_invalid_tokens_fail_at_http_auth(secured_mcp) -> None:
    url, config = secured_mcp
    with pytest.raises(ExceptionGroup) as missing:
        await ConfiguredMCPClient(config, url=url, token="").list_tools()
    assert any(
        isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 401
        for exc in missing.value.exceptions
    )
    with pytest.raises(ExceptionGroup) as invalid:
        await ConfiguredMCPClient(config, url=url, token="invalid").list_tools()
    assert any(
        isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 401
        for exc in invalid.value.exceptions
    )


@pytest.mark.asyncio
async def test_inspector_can_initialize_list_and_call_allowed_tool(secured_mcp) -> None:
    url, config = secured_mcp
    client = ConfiguredMCPClient(config, url=url, token=_token("inspector", "mcp-inspector"))
    tools = await client.list_tools()
    assert "asset.get" in {tool.name for tool in tools.tools}
    result = await client.call_tool("asset.get", {"asset_id": "ast_pump_0001"})
    assert result.isError is False
    assert result.structuredContent["error"] is None


@pytest.mark.asyncio
async def test_valid_token_without_tool_scope_is_rejected(secured_mcp) -> None:
    url, config = secured_mcp
    client = ConfiguredMCPClient(config, url=url, token=_token("reviewer", "mcp-reviewer"))
    await client.list_tools()  # Authentication succeeds; authorization is tool-specific.
    result = await client.call_tool("asset.get", {"asset_id": "ast_pump_0001"})
    assert result.isError is True
    assert "insufficient_scope" in str(result.content)


@pytest.mark.asyncio
async def test_scope_check_precedes_business_grant_check(secured_mcp) -> None:
    url, config = secured_mcp
    args = {
        "mission_id": "mis-auth",
        "route_version": 1,
        "grant_id": "missing",
        "idempotency_key": "auth-key",
    }
    reviewer = ConfiguredMCPClient(config, url=url, token=_token("reviewer", "mcp-reviewer"))
    denied = await reviewer.call_tool("mission.submit", args)
    assert denied.isError is True
    assert "insufficient_scope" in str(denied.content)

    inspector = ConfiguredMCPClient(config, url=url, token=_token("inspector", "mcp-inspector"))
    allowed = await inspector.call_tool("mission.submit", args)
    assert allowed.isError is False
    assert allowed.structuredContent["error"]["code"] == "GRANT_NOT_FOUND"
