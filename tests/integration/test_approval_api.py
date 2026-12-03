import os

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from skyops.db.base import Base
from skyops.db.session import get_db_session
from skyops.main import app
from tests.auth_helpers import auth_headers

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def client(oidc_enabled: None):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def session_override():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = session_override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()
    await engine.dispose()


def _payload() -> dict[str, str]:
    return {
        "asset_id": "ast_pump_0001",
        "goal": "Inspect pump",
        "requester_id": "ignored-by-server",
        "idempotency_key": "auth-demo-1",
    }


async def _waiting_task(client: AsyncClient, key: str = "auth-demo-1") -> str:
    inspector = auth_headers("inspector", "inspector-1")
    created = await client.post(
        "/api/tasks", json={**_payload(), "idempotency_key": key}, headers=inspector
    )
    assert created.status_code == 201, created.text
    task_id = created.json()["task_id"]
    executed = await client.post(f"/api/tasks/{task_id}/execute", headers=inspector)
    assert executed.json()["state"] == "WAITING_APPROVAL"
    return task_id


async def _approved(client: AsyncClient, task_id: str) -> str:
    inspector = auth_headers("inspector", "inspector-1")
    reviewer = auth_headers("reviewer", "reviewer-1")
    requested = await client.post(
        f"/api/tasks/{task_id}/approval-requests", json={"route_version": 1}, headers=inspector
    )
    approval_id = requested.json()["approval_id"]
    decided = await client.post(
        f"/api/approvals/{approval_id}/decision", json={"decision": "APPROVE"}, headers=reviewer
    )
    assert decided.status_code == 200, decided.text
    return approval_id


@pytest.mark.asyncio
async def test_missing_token_is_unauthorized(client: AsyncClient) -> None:
    response = await client.post("/api/tasks", json=_payload())
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


@pytest.mark.asyncio
async def test_task_ownership_is_enforced(client: AsyncClient) -> None:
    task_id = await _waiting_task(client)
    response = await client.get(
        f"/api/tasks/{task_id}", headers=auth_headers("inspector", "someone-else")
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.asyncio
async def test_reviewer_cannot_create_task(client: AsyncClient) -> None:
    response = await client.post(
        "/api/tasks", json=_payload(), headers=auth_headers("reviewer", "reviewer-1")
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_execute_without_approval_is_rejected(client: AsyncClient) -> None:
    inspector = auth_headers("inspector", "inspector-1")
    created = await client.post("/api/tasks", json=_payload(), headers=inspector)
    task_id = created.json()["task_id"]
    response = await client.post(f"/api/tasks/{task_id}/execute", headers=inspector)
    assert response.status_code == 200
    assert response.json()["state"] == "WAITING_APPROVAL"
    # A second execution without an approval must fail closed, not execute again.
    denied = await client.post(
        f"/api/tasks/{task_id}/execute", headers=auth_headers("inspector", "inspector-1")
    )
    assert denied.status_code == 409
    assert denied.json()["error"]["code"] == "CONFLICT"


@pytest.mark.asyncio
async def test_self_approval_is_rejected(client: AsyncClient) -> None:
    task_id = await _waiting_task(client)
    inspector = auth_headers("inspector", "inspector-1")
    requested = await client.post(
        f"/api/tasks/{task_id}/approval-requests", json={"route_version": 1}, headers=inspector
    )
    approval_id = requested.json()["approval_id"]
    same_subject_reviewer = auth_headers("reviewer", "inspector-1")
    response = await client.post(
        f"/api/approvals/{approval_id}/decision",
        json={"decision": "APPROVE"},
        headers=same_subject_reviewer,
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_grant_claim_is_single_use(client: AsyncClient) -> None:
    task_id = await _waiting_task(client)
    approval_id = await _approved(client, task_id)
    inspector = auth_headers("inspector", "inspector-1")
    payload = {"task_id": task_id, "route_version": 1}
    first = await client.post(
        f"/api/approvals/{approval_id}/claim", json=payload, headers=inspector
    )
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "CLAIMED"
    second = await client.post(
        f"/api/approvals/{approval_id}/claim", json=payload, headers=inspector
    )
    assert second.status_code == 409


@pytest.mark.asyncio
async def test_changed_intent_cannot_claim_grant(client: AsyncClient) -> None:
    task_id = await _waiting_task(client)
    approval_id = await _approved(client, task_id)
    response = await client.post(
        f"/api/approvals/{approval_id}/claim",
        json={"task_id": task_id, "route_version": 2},
        headers=auth_headers("inspector", "inspector-1"),
    )
    assert response.status_code == 409
