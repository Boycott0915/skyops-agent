"""Protocol-level tests for the MCP tool layer (Step 6).

A real Uvicorn server runs in a dedicated thread. The real MCP client enters
and exits its anyio task group inside each test function, avoiding the
cross-task cancel-scope problem caused by async-generator fixtures.
"""

import socket
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
import uvicorn
from mcp import ClientSession
from mcp import types as Types
from mcp.client.streamable_http import streamable_http_client

from skyops.mcp.server import build_mcp_server

pytestmark = pytest.mark.integration


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture
def mcp_url() -> AsyncIterator[str]:
    app = build_mcp_server(name="skyops-test").streamable_http_app()
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    else:
        thread.join(timeout=1)
        raise RuntimeError("uvicorn did not start")
    try:
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        assert not thread.is_alive(), "uvicorn did not stop cleanly"


@asynccontextmanager
async def open_session(url: str) -> AsyncIterator[ClientSession]:
    async with streamable_http_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session


def _text(result: Types.CallToolResult) -> str:
    assert result.content and isinstance(result.content[0], Types.TextContent)
    return result.content[0].text


def _structured(result: Types.CallToolResult) -> dict[str, Any]:
    assert result.structuredContent is not None
    return result.structuredContent  # type: ignore[return-value]


@pytest.mark.asyncio
async def test_initialize_and_list_tools(mcp_url: str) -> None:
    async with open_session(mcp_url) as session:
        tools = await session.list_tools()
        names = {t.name for t in tools.tools}
        assert {
            "asset.get",
            "asset.search",
            "workorder.search",
            "manual.search",
            "mission.submit",
            "telemetry.get",
            "route.plan",
            "route.validate",
            "mission.simulate",
            "workorder.create",
            "receipt.get",
            "knowledge.query",
        } <= names
        for tool in tools.tools:
            assert tool.inputSchema.get("type") == "object"
            assert tool.inputSchema.get("additionalProperties") is False


@pytest.mark.asyncio
async def test_asset_get_returns_structured_content(mcp_url: str) -> None:
    async with open_session(mcp_url) as session:
        result = await session.call_tool("asset.get", {"asset_id": "ast_pump_0001"})
        assert result.isError is False
        data = _structured(result)
        assert data["schema_version"] == "skyops.tool-result.v1"
        assert data["data"]["serial_no"] == "PUMP-DEMO-001"
        assert data["audit"]["request_digest"].startswith("sha256:")


@pytest.mark.asyncio
async def test_unknown_tool_is_rejected(mcp_url: str) -> None:
    async with open_session(mcp_url) as session:
        result = await session.call_tool("asset.delete_everything", {})
        assert result.isError is True


@pytest.mark.asyncio
async def test_schema_violation_is_tool_error(mcp_url: str) -> None:
    async with open_session(mcp_url) as session:
        result = await session.call_tool("asset.get", {"asset_id": "ast_pump_0001", "extra": "x"})
        assert result.isError is True
        assert "extra" in _text(result).lower() or "additional" in _text(result).lower()


@pytest.mark.asyncio
async def test_asset_not_found_is_business_error(mcp_url: str) -> None:
    async with open_session(mcp_url) as session:
        result = await session.call_tool("asset.get", {"asset_id": "ast_missing"})
        assert result.isError is False  # business outcome, not a tool failure
        data = _structured(result)
        assert data["error"]["code"] == "NOT_FOUND"


@pytest.mark.asyncio
async def test_write_tool_requires_grant(mcp_url: str) -> None:
    async with open_session(mcp_url) as session:
        result = await session.call_tool(
            "mission.submit",
            {
                "mission_id": "mis_x",
                "route_version": 1,
                "grant_id": "grt_missing",
                "idempotency_key": "k1",
            },
        )
        assert result.isError is False
        data = _structured(result)
        assert data["error"]["code"] == "GRANT_NOT_FOUND"
        assert data["data"] == {}


@pytest.mark.asyncio
async def test_write_tool_is_idempotent_on_same_key(mcp_url: str) -> None:
    async with open_session(mcp_url) as session:
        args = {
            "mission_id": "mis_y",
            "route_version": 1,
            "grant_id": "grt_missing",
            "idempotency_key": "k2",
        }
        first = _structured(await session.call_tool("mission.submit", args))
        second = _structured(await session.call_tool("mission.submit", args))
        assert first["error"] == second["error"]
        assert first["audit"]["request_digest"] == second["audit"]["request_digest"]


@pytest.mark.asyncio
async def test_audit_metadata_present_on_every_result(mcp_url: str) -> None:
    async with open_session(mcp_url) as session:
        for name, args in (
            ("asset.search", {"site_id": "SITE-DEMO-01"}),
            ("workorder.search", {"asset_id": "ast_pump_0001"}),
            ("manual.search", {"query": "belt"}),
        ):
            result = await session.call_tool(name, args)
            data = _structured(result)
            assert data["tool"] == name
            assert data["tool_version"]
            assert data["audit"]["result_digest"].startswith("sha256:")
            assert isinstance(data["audit"]["duration_ms"], int)


@pytest.mark.asyncio
async def test_route_plan_and_validate(mcp_url: str) -> None:
    async with open_session(mcp_url) as session:
        planned = _structured(
            await session.call_tool(
                "route.plan", {"asset_ids": ["ast_pump_0001"], "constraints": {"max_altitude": 20}}
            )
        )
        assert planned["error"] is None
        route = planned["data"]
        assert route["algorithm_version"] == "fixture.v1"
        assert route["distance_m"] > 0
        validated = _structured(
            await session.call_tool(
                "route.validate", {"route_id": route["route_id"], "expected_version": 1}
            )
        )
        assert validated["data"]["valid"] is True


@pytest.mark.asyncio
async def test_route_plan_rejects_unknown_asset(mcp_url: str) -> None:
    async with open_session(mcp_url) as session:
        result = _structured(
            await session.call_tool("route.plan", {"asset_ids": ["ast_missing"], "constraints": {}})
        )
        assert result["error"]["code"] == "NOT_FOUND"


@pytest.mark.asyncio
async def test_workorder_create_is_idempotent_and_conflict_safe(mcp_url: str) -> None:
    async with open_session(mcp_url) as session:
        args = {
            "task_id": "task_demo",
            "idempotency_key": "wo-key-1",
            "priority": 1,
            "evidence_ids": ["ev-demo-1"],
        }
        first = _structured(await session.call_tool("workorder.create", args))["data"]
        second = _structured(await session.call_tool("workorder.create", args))["data"]
        assert first["workorder_id"] == second["workorder_id"]
        assert second["idempotent_replay"] is True
        conflict = _structured(await session.call_tool("workorder.create", {**args, "priority": 0}))
        assert conflict["error"]["code"] == "CONFLICT"


@pytest.mark.asyncio
async def test_simulate_and_read_receipts(mcp_url: str) -> None:
    async with open_session(mcp_url) as session:
        simulated = _structured(
            await session.call_tool(
                "mission.simulate",
                {"simulation_id": "sim-1", "mission_id": "mis-sim-1", "route_version": 1},
            )
        )["data"]
        assert simulated["outcome"] == "COMPLETED"
        assert simulated["verified"] is True
        receipts = _structured(await session.call_tool("receipt.get", {"mission_id": "mis-sim-1"}))[
            "data"
        ]
        assert receipts["items"]


@pytest.mark.asyncio
async def test_simulate_unknown_outcome_is_not_success(mcp_url: str) -> None:
    async with open_session(mcp_url) as session:
        simulated = _structured(
            await session.call_tool(
                "mission.simulate",
                {
                    "simulation_id": "sim-2",
                    "mission_id": "mis-sim-2",
                    "route_version": 1,
                    "fault_profile": "drop_next_command",
                },
            )
        )["data"]
        assert simulated["outcome"] == "OUTCOME_UNKNOWN"
        assert simulated["verified"] is False


@pytest.mark.asyncio
async def test_telemetry_get(mcp_url: str) -> None:
    async with open_session(mcp_url) as session:
        result = _structured(
            await session.call_tool(
                "telemetry.get", {"asset_id": "ast_pump_0001", "window": "current"}
            )
        )
        assert result["error"] is None
        assert result["data"]["window"] == "current"
        assert len(result["data"]["points"]) == 2


@pytest.mark.asyncio
async def test_graphrag_is_available_through_mcp(mcp_url: str) -> None:
    async with open_session(mcp_url) as session:
        result = _structured(
            await session.call_tool(
                "knowledge.query",
                {"asset_id": "ast_pump_0001", "query": "belt history", "limit": 10},
            )
        )
        assert result["error"] is None
        assert result["data"]["total"] > 0
        sources = {source for item in result["data"]["items"] for source in item["source_ids"]}
        assert "wo_hist_0001" in sources
        assert "man_pump_01" in sources
