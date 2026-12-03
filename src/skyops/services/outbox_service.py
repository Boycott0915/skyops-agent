"""Reliable Outbox with leases, fences and conditional acknowledgement."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from skyops.db.models import OutboxMessage
from skyops.domain.ids import new_event_id


def _now() -> datetime:
    return datetime.now(UTC)


class OutboxError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class OutboxService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def enqueue(
        self, task_id: str, destination: str, payload: dict[str, Any]
    ) -> tuple[OutboxMessage, bool]:
        existing = await self.session.scalar(
            select(OutboxMessage).where(
                OutboxMessage.task_id == task_id, OutboxMessage.destination == destination
            )
        )
        if existing is not None:
            return existing, False
        record = OutboxMessage(
            outbox_id=new_event_id(), task_id=task_id, destination=destination, payload=payload
        )
        self.session.add(record)
        try:
            await self.session.commit()
        except IntegrityError:
            await self.session.rollback()
            existing = await self.session.scalar(
                select(OutboxMessage).where(
                    OutboxMessage.task_id == task_id, OutboxMessage.destination == destination
                )
            )
            if existing is not None:
                return existing, False
            raise
        return record, True

    async def claim(
        self, *, owner: str, limit: int = 10, lease_seconds: int = 30
    ) -> list[OutboxMessage]:
        now = _now()
        rows = list(
            await self.session.scalars(
                select(OutboxMessage)
                .where(
                    or_(
                        and_(
                            OutboxMessage.status.in_(["PENDING", "RETRY"]),
                            OutboxMessage.next_retry_at <= now,
                        ),
                        and_(
                            OutboxMessage.status == "DELIVERING",
                            OutboxMessage.lease_until.is_not(None),
                            OutboxMessage.lease_until <= now,
                        ),
                    )
                )
                .order_by(OutboxMessage.created_at)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        )
        for row in rows:
            row.status = "DELIVERING"
            row.lease_owner = owner
            row.lease_until = now + timedelta(seconds=lease_seconds)
            row.fence += 1
            row.attempts += 1
        await self.session.commit()
        return rows

    async def ack(self, outbox_id: str, *, owner: str, fence: int) -> bool:
        row = await self.session.get(OutboxMessage, outbox_id, with_for_update=True)
        if row is None:
            raise OutboxError("OUTBOX_NOT_FOUND", "message not found")
        if row.status == "DELIVERED":
            return False  # duplicate ACK is a no-op, not another delivery
        if row.status != "DELIVERING":
            raise OutboxError("OUTBOX_NOT_CLAIMED", f"message status is {row.status}")
        if row.lease_owner != owner or row.fence != fence:
            raise OutboxError("OUTBOX_STALE_FENCE", "owner/fence does not match current lease")
        if row.lease_until is None or row.lease_until <= _now():
            raise OutboxError("OUTBOX_LEASE_EXPIRED", "lease expired; another worker may reclaim")
        row.status = "DELIVERED"
        row.published_at = _now()
        row.lease_owner = None
        row.lease_until = None
        await self.session.commit()
        return True

    async def fail(self, outbox_id: str, *, owner: str, fence: int, retry_delay: int = 1) -> None:
        row = await self.session.get(OutboxMessage, outbox_id, with_for_update=True)
        if row is None:
            raise OutboxError("OUTBOX_NOT_FOUND", "message not found")
        if row.status == "DELIVERED":
            return
        if row.lease_owner != owner or row.fence != fence:
            raise OutboxError("OUTBOX_STALE_FENCE", "owner/fence does not match current lease")
        row.status = "RETRY"
        row.next_retry_at = _now() + timedelta(seconds=retry_delay)
        row.lease_owner = None
        row.lease_until = None
        await self.session.commit()
