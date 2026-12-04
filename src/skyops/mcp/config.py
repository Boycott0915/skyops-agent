"""MCP 配置模型与加载器。

配置 JSON 只保存地址、开关和限制；Token、私钥等秘密只从环境变量读取。
所有模型 extra=forbid，写错配置项会立即报错，避免静默使用错误服务。
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class MCPModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MCPAuthConfig(MCPModel):
    enabled: bool = False
    issuer: str = "http://localhost:8080/realms/skyops"
    audience: str = "skyops-api"
    jwks_url: str | None = "http://localhost:8080/realms/skyops/protocol/openid-connect/certs"
    resource_url: str = "http://127.0.0.1:8001/mcp"
    # Transport-wide scopes; individual tools additionally declare their own scope.
    required_scopes: list[str] = Field(default_factory=list)


class MCPServerConfig(MCPModel):
    name: str = "skyops"
    transport: Literal["streamable-http"] = "streamable-http"
    host: str = "127.0.0.1"
    port: int = Field(default=8001, ge=1, le=65535)
    path: str = Field(default="/mcp", pattern=r"^/")
    json_response: bool = True
    stateless_http: bool = True
    max_request_body_size: int = Field(default=4 * 1024 * 1024, ge=1024)
    session_idle_timeout: float = Field(default=1800, gt=0)
    max_sessions: int = Field(default=10000, ge=1)


class MCPClientConfig(MCPModel):
    url: str = "http://127.0.0.1:8001/mcp"
    connect_timeout_seconds: float = Field(default=5, gt=0)
    read_timeout_seconds: float = Field(default=30, gt=0)
    token_env: str = "SKYOPS_MCP_TOKEN"
    trace_propagation: bool = True


class MCPObservabilityConfig(MCPModel):
    enabled: bool = True
    service_name: str = "skyops-mcp"


class MCPConfig(MCPModel):
    server: MCPServerConfig = Field(default_factory=MCPServerConfig)
    client: MCPClientConfig = Field(default_factory=MCPClientConfig)
    auth: MCPAuthConfig = Field(default_factory=MCPAuthConfig)
    observability: MCPObservabilityConfig = Field(default_factory=MCPObservabilityConfig)
    # enabled_tools=None 表示全部已声明工具；数组则是显式白名单。
    enabled_tools: list[str] | None = None

    @model_validator(mode="after")
    def check_stateless_json_combination(self) -> MCPConfig:
        # This project intentionally uses stateless JSON Streamable HTTP. Keeping
        # both switches visible prevents accidentally falling back to legacy SSE.
        if self.server.transport != "streamable-http":
            raise ValueError("only streamable-http is supported")
        return self


def default_config_path() -> Path:
    return Path(__file__).resolve().parents[3] / "config" / "mcp.server.json"


@lru_cache(maxsize=8)
def load_mcp_config(path: str | None = None) -> MCPConfig:
    selected_path = path or os.environ.get("SKYOPS_MCP_CONFIG") or str(default_config_path())
    config_path = Path(selected_path)
    payload = json.loads(config_path.read_text(encoding="utf-8"))
    # JSON 不加载秘密。OIDC_PUBLIC_KEY_PEM 仅用于本地测试，
    # SKYOPS_MCP_TOKEN 由 Client 在运行时读取，不写入仓库。
    if "SKYOPS_MCP_AUTH_ENABLED" in os.environ:
        payload.setdefault("auth", {})["enabled"] = os.environ[
            "SKYOPS_MCP_AUTH_ENABLED"
        ].lower() in {"1", "true", "yes"}
    return MCPConfig.model_validate(payload)
