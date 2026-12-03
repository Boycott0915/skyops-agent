import json

import pytest
from pydantic import ValidationError

from skyops.mcp.config import MCPConfig, load_mcp_config
from skyops.mcp.server import build_mcp_server

pytestmark = pytest.mark.unit


def test_repository_mcp_config_is_valid_and_secret_free() -> None:
    config = load_mcp_config()
    assert config.server.transport == "streamable-http"
    assert config.server.stateless_http is True
    assert config.server.json_response is True
    assert config.client.token_env == "SKYOPS_MCP_TOKEN"
    assert "token" not in config.auth.model_dump()


def test_config_rejects_unknown_fields(tmp_path) -> None:
    path = tmp_path / "mcp.json"
    path.write_text(json.dumps({"server": {"unexpected": True}}), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_mcp_config(str(path))


def test_tool_allowlist_is_enforced_at_registration() -> None:
    payload = load_mcp_config().model_dump()
    payload["enabled_tools"] = ["asset.get"]
    server = build_mcp_server(config=MCPConfig.model_validate(payload))
    assert set(server._tool_manager._tools) == {"asset.get"}  # noqa: SLF001


def test_client_token_must_come_from_environment() -> None:
    with pytest.raises(ValidationError):
        MCPConfig.model_validate({"auth": {"enabled": True, "token": "do-not-store-me"}})
