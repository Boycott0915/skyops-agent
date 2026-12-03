import os
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from skyops.db.base import Base
from skyops.db.models import ExecutionGrant, OutboxMessage, TaskEventRecord, TaskRecord
from skyops.domain.grants import GrantError
from skyops.domain.ids import new_task_id
from skyops.security.rbac import Principal
from skyops.services.approval_service import ApprovalService
from skyops.services.outbox_service import OutboxError, OutboxService
from skyops.services.task_service import TaskService

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def session():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


def _principal(role: str, subject: str) -> Principal:
    return Principal.from_claims({"sub": subject, "roles": [role]})


async def _task(session) -> TaskRecord:  # type: ignore[no-untyped-def]
    task = TaskRecord(
        task_id=new_task_id(),
        requester_id="inspector-1",
        asset_id="ast_pump_0001",
        goal="demo",
        state="WAITING_APPROVAL",
    )
    session.add(task)
    await session.commit()
    return task


async def _approved(session, task_id: str, intent: dict) -> str:
    service = ApprovalService(session)
    approval = await service.request(task_id, _principal("inspector", "inspector-1"), intent)
    await service.decide(approval.approval_id, _principal("reviewer", "reviewer-1"), True)
    return approval.approval_id


@pytest.mark.asyncio
async def test_full_approval_and_single_use_grant(session) -> None:
    task = await _task(session)
    intent = {"task_id": task.task_id, "asset_id": task.asset_id, "route_version": 1}
    approval_id = await _approved(session, task.task_id, intent)
    service = ApprovalService(session)
    grant = await service.issue_and_claim(approval_id, task_id=task.task_id, current_intent=intent)
    assert grant.status == "CLAIMED"
    with pytest.raises(GrantError) as exc:
        await service.issue_and_claim(approval_id, task_id=task.task_id, current_intent=intent)
    assert exc.value.code == "GRANT_ALREADY_USED"


@pytest.mark.asyncio
async def test_self_approval_is_forbidden(session) -> None:
    task = await _task(session)
    intent = {"task_id": task.task_id}
    service = ApprovalService(session)
    approval = await service.request(task.task_id, _principal("inspector", "inspector-1"), intent)
    with pytest.raises(GrantError) as exc:
        await service.decide(approval.approval_id, _principal("reviewer", "inspector-1"), True)
    assert exc.value.code == "SELF_APPROVAL_FORBIDDEN"


@pytest.mark.asyncio
async def test_reviewer_role_is_required(session) -> None:
    task = await _task(session)
    service = ApprovalService(session)
    approval = await service.request(
        task.task_id, _principal("inspector", "inspector-1"), {"task_id": task.task_id}
    )
    with pytest.raises(Exception) as exc:
        await service.decide(approval.approval_id, _principal("inspector", "someone-else"), True)
    assert getattr(exc.value, "status_code", None) == 403


@pytest.mark.asyncio
async def test_changed_intent_cannot_use_old_grant(session) -> None:
    task = await _task(session)
    intent = {"task_id": task.task_id, "route_version": 1}
    approval_id = await _approved(session, task.task_id, intent)
    with pytest.raises(GrantError) as exc:
        await ApprovalService(session).issue_and_claim(
            approval_id,
            task_id=task.task_id,
            current_intent={"task_id": task.task_id, "route_version": 2},
        )
    assert exc.value.code == "INTENT_CHANGED"


@pytest.mark.asyncio
async def test_expired_grant_fails_closed(session) -> None:
    task = await _task(session)
    intent = {"task_id": task.task_id}
    approval_id = await _approved(session, task.task_id, intent)
    with pytest.raises(GrantError) as exc:
        await ApprovalService(session).issue_and_claim(
            approval_id, task_id=task.task_id, current_intent=intent, ttl_seconds=0
        )
    assert exc.value.code == "GRANT_EXPIRED"


@pytest.mark.asyncio
async def test_grant_cannot_cross_task(session) -> None:
    task = await _task(session)
    approval_id = await _approved(session, task.task_id, {"task_id": task.task_id})
    with pytest.raises(GrantError) as exc:
        await ApprovalService(session).issue_and_claim(
            approval_id, task_id="task-other", current_intent={"task_id": task.task_id}
        )
    assert exc.value.code == "TASK_MISMATCH"


@pytest.mark.asyncio
async def test_outbox_enqueue_is_unique_and_ack_is_idempotent(session) -> None:
    task = await _task(session)
    service = OutboxService(session)
    first, created = await service.enqueue(task.task_id, "simulated-callback", {"ok": True})
    second, again = await service.enqueue(task.task_id, "simulated-callback", {"ok": True})
    assert created is True and again is False
    assert first.outbox_id == second.outbox_id

    claimed = await service.claim(owner="worker-1")
    row = next(r for r in claimed if r.outbox_id == first.outbox_id)
    fence = row.fence
    assert await service.ack(row.outbox_id, owner="worker-1", fence=fence) is True
    assert await service.ack(row.outbox_id, owner="worker-1", fence=fence) is False
    refreshed = await session.get(OutboxMessage, row.outbox_id)
    assert refreshed.status == "DELIVERED"


@pytest.mark.asyncio
async def test_outbox_rejects_stale_owner_or_fence(session) -> None:
    task = await _task(session)
    service = OutboxService(session)
    record, _ = await service.enqueue(task.task_id, "simulated-callback", {})
    claimed = await service.claim(owner="worker-1")
    row = next(r for r in claimed if r.outbox_id == record.outbox_id)
    with pytest.raises(OutboxError) as exc:
        await service.ack(row.outbox_id, owner="worker-2", fence=row.fence)
    assert exc.value.code == "OUTBOX_STALE_FENCE"
    with pytest.raises(OutboxError):
        await service.ack(row.outbox_id, owner="worker-1", fence=row.fence + 1)


@pytest.mark.asyncio
async def test_outbox_active_lease_prevents_second_claim(session) -> None:
    task = await _task(session)
    service = OutboxService(session)
    await service.enqueue(task.task_id, "simulated-callback", {})
    first = await service.claim(owner="worker-1")
    assert len(first) == 1
    second = await service.claim(owner="worker-2")
    assert second == []


@pytest.mark.asyncio
async def test_outbox_failure_can_be_retried_with_new_fence(session) -> None:
    task = await _task(session)
    service = OutboxService(session)
    record, _ = await service.enqueue(task.task_id, "simulated-callback", {})
    claimed = await service.claim(owner="worker-1")
    fence = claimed[0].fence
    await service.fail(record.outbox_id, owner="worker-1", fence=fence, retry_delay=-1)
    retried = await service.claim(owner="worker-2")
    assert len(retried) == 1
    assert retried[0].fence == fence + 1
    assert retried[0].attempts == 2


@pytest.mark.asyncio
async def test_expired_delivering_lease_is_claimed_by_new_owner(session) -> None:
    task = await _task(session)
    service = OutboxService(session)
    record, _ = await service.enqueue(task.task_id, "simulated-callback", {})
    first = await service.claim(owner="worker-a", lease_seconds=30)
    assert len(first) == 1
    old_fence = first[0].fence

    # Simulate worker A disappearing without calling fail(). The lease expires,
    # so worker B must be able to recover the same DELIVERING row.
    first[0].lease_until = datetime.now(UTC) - timedelta(seconds=1)
    await session.commit()
    second = await service.claim(owner="worker-b")
    assert len(second) == 1
    recovered = second[0]
    assert recovered.outbox_id == record.outbox_id
    assert recovered.status == "DELIVERING"
    assert recovered.fence == old_fence + 1
    assert recovered.attempts == 2

    with pytest.raises(OutboxError) as stale:
        await service.ack(record.outbox_id, owner="worker-a", fence=old_fence)
    assert stale.value.code == "OUTBOX_STALE_FENCE"
    assert await service.ack(record.outbox_id, owner="worker-b", fence=recovered.fence) is True
    assert await service.ack(record.outbox_id, owner="worker-b", fence=recovered.fence) is False


@pytest.mark.asyncio
async def test_grant_and_task_changes_roll_back_together(session) -> None:
    service = TaskService(session)
    record, _ = await service.create_task(
        {
            "asset_id": "ast_pump_0001",
            "goal": "demo",
            "requester_id": "inspector-1",
            "idempotency_key": new_task_id(),
        }
    )
    waiting = await service.execute(record.task_id)
    assert waiting.state == "WAITING_APPROVAL"
    task_id = record.task_id
    intent = {
        "task_id": task_id,
        "asset_id": record.asset_id,
        "goal": record.goal,
        "route_version": 1,
    }
    approval_id = await _approved(session, record.task_id, intent)

    original_append = TaskService._append_event

    async def fail_on_grant_event(self, task, event_type, actor, payload):  # type: ignore[no-untyped-def]
        if event_type == "grant_claimed":
            raise RuntimeError("injected failure after grant flush")
        await original_append(self, task, event_type, actor, payload)

    with patch.object(TaskService, "_append_event", fail_on_grant_event):
        with pytest.raises(RuntimeError, match="injected failure"):
            await service.execute(task_id, approval_id=approval_id)

    # The approval itself was committed earlier and remains valid, but neither
    # its grant nor any task execution changes may survive the injected failure.
    refreshed = await session.get(TaskRecord, task_id)
    assert refreshed is not None and refreshed.state == "WAITING_APPROVAL"
    grants = (
        await session.scalars(
            select(ExecutionGrant).where(ExecutionGrant.approval_id == approval_id)
        )
    ).all()
    assert grants == []
    events = (
        await session.scalars(
            select(TaskEventRecord).where(
                TaskEventRecord.task_id == task_id,
                TaskEventRecord.event_type == "grant_claimed",
            )
        )
    ).all()
    assert events == []

    # Retrying the same approved intent now succeeds exactly once.
    completed = await service.execute(task_id, approval_id=approval_id)
    assert completed.state == "SUCCEEDED"
    grants = (
        await session.scalars(
            select(ExecutionGrant).where(ExecutionGrant.approval_id == approval_id)
        )
    ).all()
    assert len(grants) == 1 and grants[0].status == "CLAIMED"
    events = (
        await session.scalars(
            select(TaskEventRecord).where(
                TaskEventRecord.task_id == task_id,
                TaskEventRecord.event_type == "grant_claimed",
            )
        )
    ).all()
    assert len(events) == 1
