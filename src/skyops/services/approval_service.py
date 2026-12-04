"""PostgreSQL 审批与一次性执行授权。

这里区分三件事：提交申请（PENDING）、审批决定（APPROVED/REJECTED）、
消费执行机会（CLAIMED）。审批通过不等于任务已经执行成功。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from skyops.db.models import Approval, ExecutionGrant, TaskRecord
from skyops.domain.grants import GrantError, GrantIssuer
from skyops.domain.ids import new_approval_id, new_grant_id
from skyops.security.rbac import Principal


def _now() -> datetime:
    return datetime.now(UTC)


class ApprovalService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def request(
        self, task_id: str, requester: Principal, intent: dict[str, Any], ttl_seconds: int = 300
    ) -> Approval:
        requester.require_scope("task:create")
        task = await self.session.get(TaskRecord, task_id)
        if task is None:
            raise GrantError("TASK_NOT_FOUND", "task not found")
        if task.requester_id != requester.subject:
            raise GrantError("TASK_OWNERSHIP_MISMATCH", "only the requester can request approval")
        # intent_digest 绑定任务、设备、目标和路线版本；审批后改参，
        # 再计算出的摘要就不同，旧批准不能继续执行。
        digest = GrantIssuer.digest(intent)
        approval = Approval(
            approval_id=new_approval_id(),
            task_id=task_id,
            requester_id=requester.subject,
            status="PENDING",
            intent_digest=digest,
            expires_at=_now() + timedelta(seconds=ttl_seconds),
        )
        self.session.add(approval)
        await self.session.commit()
        return approval

    async def decide(self, approval_id: str, reviewer: Principal, approve: bool) -> Approval:
        reviewer.require_scope("approval:write")
        # 决策时锁住审批行，防止两个审批人同时把 PENDING 改成不同结果。
        approval = await self.session.scalar(
            select(Approval).where(Approval.approval_id == approval_id).with_for_update()
        )
        if approval is None:
            raise GrantError("APPROVAL_NOT_FOUND", "approval not found")
        if approval.status != "PENDING":
            raise GrantError("APPROVAL_ALREADY_DECIDED", "approval was already decided")
        if approval.expires_at <= _now():
            approval.status = "EXPIRED"
            await self.session.commit()
            raise GrantError("APPROVAL_EXPIRED", "approval request expired")
        if approval.requester_id == reviewer.subject:
            # 即使拥有 approval:write，也不能审批自己发起的任务。
            raise GrantError("SELF_APPROVAL_FORBIDDEN", "requester and reviewer must differ")
        approval.reviewer_id = reviewer.subject
        approval.status = "APPROVED" if approve else "REJECTED"
        approval.decided_at = _now()
        await self.session.commit()
        return approval

    async def issue_and_claim(
        self,
        approval_id: str,
        *,
        task_id: str,
        current_intent: dict[str, Any],
        ttl_seconds: int = 60,
        commit: bool = True,
    ) -> ExecutionGrant:
        """签发并消费一次性 Grant。

        commit=False 时由外层 Service 持有事务，使 Grant、任务状态和事件
        一起提交；独立 /claim 接口默认自行提交。这里的 CLAIMED 只表示
        执行机会已消费，不代表外部动作已经成功。
        """
        # 再锁一次审批及关联 Grant：并发请求不能凭同一份批准各领一次。
        approval = await self.session.scalar(
            select(Approval).where(Approval.approval_id == approval_id).with_for_update()
        )
        if approval is None:
            raise GrantError("APPROVAL_NOT_FOUND", "approval not found")
        if approval.status != "APPROVED":
            raise GrantError("APPROVAL_NOT_APPROVED", "approval has not been approved")
        if approval.task_id != task_id:
            raise GrantError("TASK_MISMATCH", "approval belongs to another task")
        if approval.expires_at <= _now():
            raise GrantError("APPROVAL_EXPIRED", "approval expired")
        digest = GrantIssuer.digest(current_intent)
        if approval.intent_digest != digest:
            raise GrantError("INTENT_CHANGED", "approved intent no longer matches current intent")

        grant = await self.session.scalar(
            select(ExecutionGrant)
            .where(ExecutionGrant.approval_id == approval_id)
            .with_for_update()
        )
        now = _now()
        if grant is None:
            grant = ExecutionGrant(
                grant_id=new_grant_id(),
                approval_id=approval_id,
                task_id=task_id,
                intent_digest=digest,
                status="ISSUED",
                issued_at=now,
                expires_at=now + timedelta(seconds=ttl_seconds),
            )
            self.session.add(grant)
            await self.session.flush()
        if grant.status != "ISSUED":
            # 第二次领取会在这里被拒绝，而不是重复执行外部动作。
            raise GrantError("GRANT_ALREADY_USED", f"grant status is {grant.status}")
        if grant.expires_at <= now:
            raise GrantError("GRANT_EXPIRED", "grant expired")
        # 行锁已挡住并发；状态检查再挡住重放。
        grant.status = "CLAIMED"
        grant.claimed_at = now
        if commit:
            await self.session.commit()
        else:
            await self.session.flush()
        return grant
