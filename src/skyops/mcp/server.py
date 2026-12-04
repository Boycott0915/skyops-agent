"""基于官方 MCP SDK 的 Streamable HTTP 工具层。

学习主线：
1. 每个工具用 Pydantic 模型生成严格 JSON Schema；
2. StrictTool 在 FastMCP 函数签名模型可能丢弃额外字段之前，
   先校验客户端传来的原始 arguments，再检查工具级 Scope；
3. 业务函数返回统一信封，协议错误与业务错误分开；
4. JSON + 无状态仍属于 Streamable HTTP，便于独立部署和干净关闭。

写工具还必须通过 Grant/幂等检查，不能仅凭模型给出的参数直接执行。
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any, ClassVar, Literal

from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.fastmcp.tools.base import Tool
from pydantic import BaseModel, ConfigDict, Field

from skyops.core.config import get_settings
from skyops.demo.fixtures import find_asset, load_fixtures
from skyops.domain.grants import GrantError, GrantIssuer
from skyops.domain.ids import new_workorder_id
from skyops.knowledge.demo import seed_demo_knowledge
from skyops.knowledge.service import GraphRAGService
from skyops.mcp.auth import OIDCTokenVerifier
from skyops.mcp.config import MCPConfig, load_mcp_config
from skyops.security.oidc import OIDCVerifier
from skyops.simulation.faults import FaultProfile
from skyops.simulation.simulator import Simulator

TOOL_RESULT_SCHEMA = "skyops.tool-result.v1"
SERVER_VERSION = "1.0.0"
_issuer = GrantIssuer()
# 这些只是进程内协议样例：GrantIssuer、航线、工单和回执都会在
# MCP 进程重启后丢失。数据库版审批与 Outbox 位于 services/，不在本工具层。
_routes: dict[str, dict[str, Any]] = {}
_workorders: dict[str, dict[str, Any]] = {}
_workorder_hashes: dict[str, str] = {}
_receipts: dict[str, list[dict[str, Any]]] = {}


class _StrictModel(BaseModel):
    # extra=forbid 同时作用于 Python 校验和生成的 JSON Schema：
    # 客户端多传字段时必须失败，不能静默忽略。
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AssetGetIn(_StrictModel):
    asset_id: str = Field(min_length=1, max_length=64)


class AssetSearchIn(_StrictModel):
    site_id: str | None = Field(default=None, max_length=64)
    asset_type: Literal["pumpjack", "storage_tank"] | None = None
    limit: int = Field(default=10, ge=1, le=50)


class WorkorderSearchIn(_StrictModel):
    asset_id: str = Field(min_length=1, max_length=64)
    limit: int = Field(default=10, ge=1, le=50)


class ManualSearchIn(_StrictModel):
    query: str = Field(min_length=1, max_length=200)
    asset_type: Literal["pumpjack", "storage_tank"] | None = None
    limit: int = Field(default=5, ge=1, le=20)


class MissionSubmitIn(_StrictModel):
    mission_id: str = Field(min_length=1, max_length=64)
    route_version: int = Field(ge=1)
    grant_id: str = Field(min_length=1, max_length=64)
    idempotency_key: str = Field(min_length=1, max_length=128)


class TelemetryGetIn(_StrictModel):
    asset_id: str = Field(min_length=1, max_length=64)
    window: Literal["current", "1h", "24h"] = "current"


class RoutePlanIn(_StrictModel):
    asset_ids: list[str] = Field(min_length=1, max_length=10)
    constraints: dict[str, Any] = Field(default_factory=dict)


class RouteValidateIn(_StrictModel):
    route_id: str = Field(min_length=1, max_length=64)
    expected_version: int = Field(ge=1)


class MissionSimulateIn(_StrictModel):
    simulation_id: str = Field(min_length=1, max_length=64)
    mission_id: str = Field(min_length=1, max_length=64)
    route_version: int = Field(ge=1)
    fault_profile: Literal["none", "drop_next_command", "duplicate_receipt"] = "none"


class WorkorderCreateIn(_StrictModel):
    task_id: str = Field(min_length=1, max_length=64)
    idempotency_key: str = Field(min_length=1, max_length=128)
    priority: int = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(max_length=50)


class ReceiptGetIn(_StrictModel):
    mission_id: str = Field(min_length=1, max_length=64)
    cursor: int = Field(default=0, ge=0)


class KnowledgeQueryIn(_StrictModel):
    asset_id: str = Field(min_length=1, max_length=64)
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=10, ge=1, le=20)


class StrictTool(Tool):
    """先校验原始参数和工具 Scope，再把调用交给 FastMCP。"""

    models: ClassVar[dict[str, type[BaseModel]]] = {}
    required_scope: str | None = None
    auth_required: bool = False

    async def run(
        self,
        arguments: dict[str, Any],
        context: Any = None,
        convert_result: bool = False,
    ) -> Any:
        # 必须在 super().run() 之前做：FastMCP 的函数签名模型可能
        # 先丢弃 extra 字段，之后就无法发现客户端多传了参数。
        self.models[self.name].model_validate(arguments)
        if self.auth_required and self.required_scope:
            request = context.request_context.request if context is not None else None
            # 官方鉴权中间件把 AccessToken.scopes 放在 request.scope['auth']。
            # 这里检查“能否调用这个工具”，与“这次写入是否获批”分开。
            credentials = request.scope.get("auth") if request is not None else None
            scopes = set(getattr(credentials, "scopes", []))
            if "*" not in scopes and self.required_scope not in scopes:
                raise ToolError(f"insufficient_scope: {self.required_scope}")
        return await super().run(arguments, context, convert_result)


def _digest(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return "sha256:" + hashlib.sha256(payload.encode()).hexdigest()


def _envelope(
    tool: str, started: float, args: dict[str, Any], data: Any, error: dict[str, str] | None
) -> dict[str, Any]:
    return {
        "schema_version": TOOL_RESULT_SCHEMA,
        "tool": tool,
        "tool_version": SERVER_VERSION,
        "run_id": None,  # 独立 MCP 调用没有关联业务 Run 时保持为空。
        "data": data,
        "error": error,
        "audit": {
            "duration_ms": int((time.perf_counter() - started) * 1000),
            "request_digest": _digest(args),
            "result_digest": _digest({"data": data, "error": error}),
        },
    }


def _ok(tool: str, started: float, args: dict[str, Any], data: Any) -> dict[str, Any]:
    return _envelope(tool, started, args, data, None)


def _fail(
    tool: str, started: float, args: dict[str, Any], code: str, message: str
) -> dict[str, Any]:
    return _envelope(tool, started, args, {}, {"code": code, "message": message})


def _register(
    server: FastMCP,
    fn: Any,
    *,
    name: str,
    description: str,
    model: type[BaseModel],
    required_scope: str,
    auth_required: bool,
) -> None:
    # 先用官方 Tool 提取函数信息，再用我们的输入 Model 覆盖参数 Schema，
    # 使工具发现阶段就能看到 additionalProperties=false。
    base = Tool.from_function(
        fn, name=name, description=description
    )  # 根据 Python 函数创建 MCP SDK 的基础 Tool 对象
    base.parameters = (
        model.model_json_schema()
    )  # ：根据输入 Model 生成参数 Schema，供 Client 发现工具时查看
    strict = StrictTool(**base.__dict__, required_scope=required_scope, auth_required=auth_required)
    StrictTool.models[name] = model
    # SDK v1.30 没有“注册既有 Tool 对象”的公开 API，只能在这里做
    # 私有适配。升级 SDK 时必须用协议测试防止这个入口失效。
    server._tool_manager._tools[name] = (
        strict  # 把工具登记到 Server 的工具管理器，Client 才能发现和调用它
    )


# 第205行：定义“组装 MCP Server”的函数
def build_mcp_server(name: str | None = None, config: MCPConfig | None = None) -> FastMCP:
    cfg = config or load_mcp_config()
    token_verifier = None
    auth_settings = None
    if cfg.auth.enabled:
        base_settings = get_settings()
        oidc_settings = base_settings.model_copy(
            update={
                "oidc_issuer": cfg.auth.issuer,
                "oidc_audience": cfg.auth.audience,
                "oidc_jwks_url": cfg.auth.jwks_url,
            }
        )
        token_verifier = OIDCTokenVerifier(OIDCVerifier(oidc_settings))
        # 我们的 audience 是 skyops-api（不是 URL），由 OIDCVerifier 校验；
        # 因此这里显式关闭 URL resource 比对，不能靠它替代 aud 校验。
        auth_settings = AuthSettings(
            issuer_url=cfg.auth.issuer,
            resource_server_url=cfg.auth.resource_url,
            required_scopes=cfg.auth.required_scopes,
            validate_token_resource=False,
        )
    server = FastMCP(
        name=name or cfg.server.name,
        instructions="SkyOps inspection tools. Read tools are safe; write tools need a grant.",
        host=cfg.server.host,
        port=cfg.server.port,
        streamable_http_path=cfg.server.path,
        json_response=cfg.server.json_response,
        stateless_http=cfg.server.stateless_http,
        max_request_body_size=cfg.server.max_request_body_size,
        session_idle_timeout=cfg.server.session_idle_timeout,
        max_sessions=cfg.server.max_sessions,
        token_verifier=token_verifier,
        auth=auth_settings,
    )

    def asset_get(asset_id: str) -> dict[str, Any]:
        started = time.perf_counter()
        args = {"asset_id": asset_id}
        asset = find_asset(asset_id)
        if asset is None:
            return _fail("asset.get", started, args, "NOT_FOUND", f"asset {asset_id} not found")
        return _ok("asset.get", started, args, asset)

    def asset_search(
        site_id: str | None = None, asset_type: str | None = None, limit: int = 10
    ) -> dict[str, Any]:
        started = time.perf_counter()
        args = {"site_id": site_id, "asset_type": asset_type, "limit": limit}
        rows = [
            a
            for a in load_fixtures()["assets"]
            if (site_id is None or a["site_id"] == site_id)
            and (asset_type is None or a["asset_type"] == asset_type)
        ]
        return _ok("asset.search", started, args, {"items": rows[:limit], "total": len(rows)})

    def workorder_search(asset_id: str, limit: int = 10) -> dict[str, Any]:
        started = time.perf_counter()
        args = {"asset_id": asset_id, "limit": limit}
        rows = [w for w in load_fixtures()["historical_workorders"] if w["asset_id"] == asset_id]
        return _ok("workorder.search", started, args, {"items": rows[:limit], "total": len(rows)})

    def manual_search(query: str, asset_type: str | None = None, limit: int = 5) -> dict[str, Any]:
        started = time.perf_counter()
        args = {"query": query, "asset_type": asset_type, "limit": limit}
        q = query.lower()
        rows = [
            s
            for s in load_fixtures()["manual_sections"]
            if (asset_type is None or s["asset_type"] == asset_type)
            and (q in s["title"].lower() or q in s["content"].lower())
        ]
        return _ok("manual.search", started, args, {"items": rows[:limit], "total": len(rows)})

    def mission_submit(
        mission_id: str, route_version: int, grant_id: str, idempotency_key: str
    ) -> dict[str, Any]:
        started = time.perf_counter()
        args = {
            "mission_id": mission_id,
            "route_version": route_version,
            "grant_id": grant_id,
            "idempotency_key": idempotency_key,
        }
        try:
            _issuer.claim(grant_id, current_intent_digest="", mission_id=mission_id)
        except GrantError as exc:
            return _fail("mission.submit", started, args, exc.code, exc.message)
        return _ok(
            "mission.submit",
            started,
            args,
            {"mission_id": mission_id, "accepted": True, "route_version": route_version},
        )

    def telemetry_get(asset_id: str, window: str = "current") -> dict[str, Any]:
        started = time.perf_counter()
        args = {"asset_id": asset_id, "window": window}
        if find_asset(asset_id) is None:
            return _fail("telemetry.get", started, args, "NOT_FOUND", "asset not found")
        # 合成遥测：只为协议测试提供确定性数据，不代表真实设备读数。
        data = {
            "asset_id": asset_id,
            "window": window,
            "points": [
                {"tick": 0, "battery_pct": 100.0, "status": "IDLE"},
                {"tick": 1, "battery_pct": 98.0, "status": "AIRBORNE"},
            ],
        }
        return _ok("telemetry.get", started, args, data)

    def route_plan(asset_ids: list[str], constraints: dict[str, Any]) -> dict[str, Any]:
        started = time.perf_counter()
        args = {"asset_ids": asset_ids, "constraints": constraints}
        assets = [find_asset(asset_id) for asset_id in asset_ids]
        if any(asset is None for asset in assets):
            return _fail("route.plan", started, args, "NOT_FOUND", "one or more assets not found")
        waypoints = [
            {
                "asset_id": asset["asset_id"],
                "x": asset["position"]["x"],
                "y": asset["position"]["y"],
                "z": 20.0,
            }
            for asset in assets
            if asset is not None
        ]
        route_id = "route_" + _digest(args).removeprefix("sha256:")[:16]
        distance = 0.0
        previous = (0.0, 0.0, 0.0)
        for point in waypoints:
            target = (point["x"], point["y"], point["z"])
            distance += sum((target[i] - previous[i]) ** 2 for i in range(3)) ** 0.5
            previous = target
        route = {
            "route_id": route_id,
            "version": 1,
            "waypoints": waypoints,
            "constraint_digest": _digest(constraints),
            "algorithm_version": "fixture.v1",
            "distance_m": distance,
        }
        _routes[route_id] = route
        return _ok("route.plan", started, args, route)

    def route_validate(route_id: str, expected_version: int) -> dict[str, Any]:
        started = time.perf_counter()
        args = {"route_id": route_id, "expected_version": expected_version}
        route = _routes.get(route_id)
        if route is None:
            return _fail("route.validate", started, args, "NOT_FOUND", "route plan not found")
        if route["version"] != expected_version:
            return _fail("route.validate", started, args, "CONFLICT", "route version mismatch")
        sim = Simulator()
        sim.reset()
        sim.takeoff(route_id)
        reasons: list[str] = []
        for point in route["waypoints"]:
            result = sim.fly_to(route_id, point["x"], point["y"], point["z"])
            if not result.accepted:
                reasons.append(result.reason or "REJECTED")
        return _ok(
            "route.validate",
            started,
            args,
            {
                "route_id": route_id,
                "version": expected_version,
                "valid": not reasons,
                "reasons": reasons,
            },
        )

    def mission_simulate(
        simulation_id: str, mission_id: str, route_version: int, fault_profile: str = "none"
    ) -> dict[str, Any]:
        started = time.perf_counter()
        args = {
            "simulation_id": simulation_id,
            "mission_id": mission_id,
            "route_version": route_version,
            "fault_profile": fault_profile,
        }
        sim = Simulator()
        sim.reset()
        sim.takeoff(mission_id)
        if fault_profile != "none":
            sim.set_faults(FaultProfile(**{fault_profile: True}))
        fly = sim.fly_to(mission_id, 0.0, 100.0, 20.0)
        if not fly.accepted:
            outcome = fly.reason or "REJECTED"
            verified = False
        else:
            sim.capture(mission_id, "cam-main")
            sim.return_home(mission_id)
            outcome = "COMPLETED" if sim.state.status == "IDLE" else "INCOMPLETE"
            verified = sim.state.status == "IDLE" and bool(sim.evidence)
        _receipts[mission_id] = [
            {"receipt_id": receipt_id, "result": 0}
            for receipt_id in sim.snapshot().applied_receipt_ids
        ]
        return _ok(
            "mission.simulate",
            started,
            args,
            {
                "simulation_id": simulation_id,
                "mission_id": mission_id,
                "route_version": route_version,
                "outcome": outcome,
                "verified": verified,
                "snapshot": sim.snapshot().to_dict(),
            },
        )

    def workorder_create(
        task_id: str, idempotency_key: str, priority: int, evidence_ids: list[str]
    ) -> dict[str, Any]:
        started = time.perf_counter()
        args = {
            "task_id": task_id,
            "idempotency_key": idempotency_key,
            "priority": priority,
            "evidence_ids": evidence_ids,
        }
        request_hash = _digest(args)
        if idempotency_key in _workorder_hashes:
            if _workorder_hashes[idempotency_key] != request_hash:
                return _fail(
                    "workorder.create",
                    started,
                    args,
                    "CONFLICT",
                    "idempotency key reused with different payload",
                )
            existing = _workorders[idempotency_key]
            return _ok("workorder.create", started, args, {**existing, "idempotent_replay": True})
        workorder = {
            "workorder_id": new_workorder_id(),
            "task_id": task_id,
            "priority": priority,
            "evidence_ids": evidence_ids,
            "status": "DISPATCHED",
            "idempotent_replay": False,
        }
        _workorders[idempotency_key] = workorder
        _workorder_hashes[idempotency_key] = request_hash
        return _ok("workorder.create", started, args, workorder)

    def receipt_get(mission_id: str, cursor: int = 0) -> dict[str, Any]:
        started = time.perf_counter()
        args = {"mission_id": mission_id, "cursor": cursor}
        rows = _receipts.get(mission_id, [])
        return _ok(
            "receipt.get",
            started,
            args,
            {"mission_id": mission_id, "items": rows[cursor:], "next_cursor": len(rows)},
        )

    async def knowledge_query(asset_id: str, query: str, limit: int = 10) -> dict[str, Any]:
        started = time.perf_counter()
        args = {"asset_id": asset_id, "query": query, "limit": limit}
        graph, vector = await seed_demo_knowledge()
        service = GraphRAGService(graph, vector)
        candidates = await service.query(asset_id, query, limit=limit)
        items = [
            {
                "candidate_id": item.candidate_id,
                "kind": item.kind,
                "source": item.source,
                "score": item.score,
                "source_ids": item.source_ids,
                "metadata": item.metadata,
            }
            for item in candidates
        ]
        return _ok("knowledge.query", started, args, {"items": items, "total": len(items)})

    registrations = (
        (
            asset_get,  # 真正执行查询的 Python 函数
            "asset.get",  # Client 调用时使用的工具名
            "Look up a synthetic asset by ID.",  # 工具用途说明，供 Client 发现工具时阅读
            AssetGetIn,  # 参数合同：调用时必须传什么样的数据
            "asset:read",  # 调用该工具需要的权限 Scope
        ),
        (
            asset_search,
            "asset.search",
            "List synthetic assets by site/type.",
            AssetSearchIn,
            "asset:read",
        ),
        (
            workorder_search,
            "workorder.search",
            "List historical work orders for an asset.",
            WorkorderSearchIn,
            "workorder:read",
        ),
        (
            manual_search,
            "manual.search",
            "Search synthetic manual sections by keyword.",
            ManualSearchIn,
            "knowledge:read",
        ),
        (
            mission_submit,
            "mission.submit",
            "Submit a mission with a single-use grant.",
            MissionSubmitIn,
            "mission:write",
        ),
        (telemetry_get, "telemetry.get", "Read synthetic telemetry.", TelemetryGetIn, "asset:read"),
        (
            route_plan,
            "route.plan",
            "Create a versioned candidate route.",
            RoutePlanIn,
            "route:write",
        ),
        (
            route_validate,
            "route.validate",
            "Validate a route deterministically.",
            RouteValidateIn,
            "route:write",
        ),
        (
            mission_simulate,
            "mission.simulate",
            "Run a deterministic simulation.",
            MissionSimulateIn,
            "mission:simulate",
        ),
        (
            workorder_create,
            "workorder.create",
            "Create an idempotent work order.",
            WorkorderCreateIn,
            "workorder:write",
        ),
        (receipt_get, "receipt.get", "Read simulated receipts.", ReceiptGetIn, "mission:read"),
        (
            knowledge_query,
            "knowledge.query",
            "Query graph and vector evidence.",
            KnowledgeQueryIn,
            "knowledge:read",
        ),
    )
    for fn, tool_name, description, model, scope in registrations:
        # enabled_tools=None 注册全部声明工具；配置成数组时，未列出的
        # 工具在注册阶段就消失，客户端无法通过名称绕过白名单。
        if cfg.enabled_tools is not None and tool_name not in cfg.enabled_tools:
            continue
        _register(
            server,
            fn,
            name=tool_name,
            description=description,
            model=model,
            required_scope=scope,
            auth_required=cfg.auth.enabled,
        )

    return server
