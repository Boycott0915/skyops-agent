"""最小巡检闭环的端到端验收测试（Step 4）。

这些测试使用真实 PostgreSQL，因为本步骤的关键就是任务状态能够跨请求、
跨进程保留，而不是只在内存里暂时存在。
"""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from skyops.db.session import get_db_session
from skyops.main import app

pytestmark = pytest.mark.integration

pg = pytest.importorskip("asyncpg")


@pytest.fixture
async def client(pg_url: str, pg_engine_clean):
    engine = create_async_engine(pg_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def session_override():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = session_override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.fixture
def pg_url() -> str:
    import os

    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return url.replace("postgresql://", "postgresql+asyncpg://", 1)


@pytest.fixture
async def pg_engine_clean(pg_url: str):
    """每个测试前重置业务表，保证测试之间互不影响。"""
    from skyops.db.base import Base
    from skyops.demo.fixtures import load_fixtures  # noqa: F401  (ensure demo module loaded)

    engine = create_async_engine(pg_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


def _create_payload() -> dict[str, str]:
    return {
        "asset_id": "ast_pump_0001",
        "goal": "Inspect pumpjack belt and gearbox",
        "requester_id": "user_inspector_01",
        "idempotency_key": "key-normal-001",
    }


@pytest.mark.asyncio
async def test_normal_task_reaches_succeeded_with_evidence(
    client: AsyncClient, oidc_enabled: None
) -> None:
    from tests.auth_helpers import auth_headers

    inspector = auth_headers("inspector", "inspector-1")
    reviewer = auth_headers("reviewer", "reviewer-1")
    created = await client.post("/api/tasks", json=_create_payload(), headers=inspector)
    assert created.status_code == 201, created.text
    task = created.json()
    task_id = task["task_id"]
    assert task["state"] == "INTAKE"
    assert task["requester_id"] == "inspector-1"

    # 第一次执行必须停在审批边界，不能自动批准。
    first = await client.post(f"/api/tasks/{task_id}/execute", headers=inspector)
    assert first.status_code == 200, first.text
    assert first.json()["state"] == "WAITING_APPROVAL"
    assert first.json()["verification"]["verified"] is False

    requested = await client.post(
        f"/api/tasks/{task_id}/approval-requests", json={"route_version": 1}, headers=inspector
    )
    approval_id = requested.json()["approval_id"]
    decided = await client.post(
        f"/api/approvals/{approval_id}/decision", json={"decision": "APPROVE"}, headers=reviewer
    )
    assert decided.status_code == 200, decided.text

    executed = await client.post(
        f"/api/tasks/{task_id}/execute", params={"approval_id": approval_id}, headers=inspector
    )
    assert executed.status_code == 200, executed.text
    body = executed.json()
    assert body["state"] == "SUCCEEDED"
    assert body["verification"]["verified"] is True
    assert len(body["evidence_ids"]) >= 1

    fetched = await client.get(f"/api/tasks/{task_id}", headers=inspector)
    assert fetched.json()["state"] == "SUCCEEDED"
    assert fetched.json()["version"] == body["version"]


@pytest.mark.asyncio
async def test_failed_execution_does_not_fake_success(client: AsyncClient) -> None:
    created = await client.post(
        "/api/tasks", json={**_create_payload(), "idempotency_key": "key-fault-001"}
    )
    task_id = created.json()["task_id"]
    executed = await client.post(
        f"/api/tasks/{task_id}/execute", params={"fault": "drop_next_command"}
    )
    assert executed.status_code == 200
    body = executed.json()
    assert body["state"] == "MANUAL_REVIEW"
    assert body["verification"]["verified"] is False
    # 任何状态或返回字段都不能声称任务已经成功。
    assert body["state"] != "SUCCEEDED"


@pytest.mark.asyncio
async def test_idempotent_create_returns_same_task(client: AsyncClient) -> None:
    payload = {**_create_payload(), "idempotency_key": "key-idem-001"}
    first = await client.post("/api/tasks", json=payload)
    second = await client.post("/api/tasks", json=payload)
    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["task_id"] == second.json()["task_id"]


@pytest.mark.asyncio
async def test_same_key_different_payload_is_conflict(client: AsyncClient) -> None:
    first = await client.post(
        "/api/tasks", json={**_create_payload(), "idempotency_key": "key-conflict-001"}
    )
    assert first.status_code == 201
    second = await client.post(
        "/api/tasks",
        json={**_create_payload(), "idempotency_key": "key-conflict-001", "goal": "Different goal"},
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "CONFLICT"


@pytest.mark.asyncio
async def test_cancel_before_execution(client: AsyncClient) -> None:
    created = await client.post(
        "/api/tasks", json={**_create_payload(), "idempotency_key": "key-cancel-001"}
    )
    task_id = created.json()["task_id"]
    cancelled = await client.post(f"/api/tasks/{task_id}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["state"] == "CANCELLED"
    # 已到终态后，再次执行必须被拒绝。
    again = await client.post(f"/api/tasks/{task_id}/execute")
    assert again.status_code == 409


@pytest.mark.asyncio
async def test_unknown_asset_is_rejected_at_intake(client: AsyncClient) -> None:
    created = await client.post(
        "/api/tasks",
        json={**_create_payload(), "asset_id": "ast_missing", "idempotency_key": "key-missing-001"},
    )
    assert created.status_code == 422
    assert created.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.asyncio
async def test_events_are_readable_in_order(client: AsyncClient) -> None:
    created = await client.post(
        "/api/tasks", json={**_create_payload(), "idempotency_key": "key-events-001"}
    )
    task_id = created.json()["task_id"]
    await client.post(f"/api/tasks/{task_id}/execute")
    events = await client.get(f"/api/tasks/{task_id}/events")
    assert events.status_code == 200
    rows = events.json()
    assert [r["seq"] for r in rows] == sorted(r["seq"] for r in rows)
    types = [r["event_type"] for r in rows]
    assert "task_created" in types
    assert "state_changed" in types
    assert "evidence_recorded" in types


@pytest.mark.asyncio
async def test_concurrent_same_idempotency_key_creates_one_task(client: AsyncClient) -> None:
    payload = {**_create_payload(), "idempotency_key": "key-concurrent-001"}
    responses = await asyncio.gather(*[client.post("/api/tasks", json=payload) for _ in range(10)])
    assert all(r.status_code in (200, 201) for r in responses)
    assert len({r.json()["task_id"] for r in responses}) == 1
