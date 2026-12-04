"""可靠 Outbox：用租约和 fence 协调多个 Worker 的领取与确认。

“领取成功”只说明取得一段时间内的处理权，不等于外部投递成功。
"""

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
                    # 两类消息可以领取：
                    # 1. 已到重试时间的 PENDING/RETRY；
                    # 2. 原 Worker 消失、租约已到期的 DELIVERING。
                    # 第二类不能漏掉，否则进程崩溃后消息会永久卡住。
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
                # 行锁阻止两个 Worker 同时领取同一行；SKIP LOCKED 让
                # 其他 Worker 跳过已被锁定的消息，而不是排队等待。
                .with_for_update(skip_locked=True)
            )
        )
        for row in rows:
            row.status = "DELIVERING"
            row.lease_owner = owner
            row.lease_until = now + timedelta(seconds=lease_seconds)
            # fence 是“第几次领取”的代次。旧 Worker 再醒来时，
            # 它持有的旧 fence 将无法通过 ACK 校验。
            row.fence += 1
            row.attempts += 1
        await self.session.commit()
        return rows

    async def ack(self, outbox_id: str, *, owner: str, fence: int) -> bool:
        row = await self.session.get(OutboxMessage, outbox_id, with_for_update=True)
        if row is None:
            raise OutboxError("OUTBOX_NOT_FOUND", "message not found")
        if row.status == "DELIVERED":
            # 重复 ACK 返回 False，不再次投递，也不当成新成功。
            return False
        if row.status != "DELIVERING":
            raise OutboxError("OUTBOX_NOT_CLAIMED", f"message status is {row.status}")
        if row.lease_owner != owner or row.fence != fence:
            # owner 和 fence 必须同时匹配，防止旧 Worker 覆盖新接管者。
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
