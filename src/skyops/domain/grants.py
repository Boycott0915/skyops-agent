"""与审批绑定、短期有效、只能消费一次的执行授权。

Grant 是高风险工具调用的唯一执行凭据，绑定：

* 已批准的 ``approval_id``，上游已强制申请人与审批人不同；
* 批准参数的精确 ``intent_digest``；
* 授权对应的 ``mission_id``；
* 基于实际时间的过期时间。

领取即消费。参数变化、任务不符、授权过期或重复领取都必须失败关闭，
并返回稳定的错误码。

这里的内存实现只用于小型协议和状态测试。数据库实现位于
`services/approval_service.py`，使用行锁和唯一约束保持相同语义。
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class GrantStatus(StrEnum):
    ISSUED = "ISSUED"
    CLAIMED = "CLAIMED"
    EXPIRED = "EXPIRED"


class GrantError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ApprovalRecord:
    approval_id: str
    status: str
    intent_digest: str


@dataclass
class Grant:
    grant_id: str
    approval_id: str
    mission_id: str
    intent_digest: str
    issued_at: float
    expires_at: float
    status: GrantStatus = GrantStatus.ISSUED


class GrantIssuer:
    def __init__(self, *, now: Callable[[], float] | None = None) -> None:
        self._now = now or time.time
        self._approvals: dict[str, ApprovalRecord] = {}
        self._grants: dict[str, Grant] = {}

    # ----------------------------------------------------------- 辅助函数
    @staticmethod
    def digest(intent: dict[str, Any]) -> str:
        """生成与字段顺序无关的稳定审批意图摘要。"""
        payload = json.dumps(intent, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode()).hexdigest()

    def record_approval(self, approval_id: str, *, status: str, intent_digest: str) -> None:
        self._approvals[approval_id] = ApprovalRecord(approval_id, status, intent_digest)

    # ------------------------------------------------------------ 命令操作
    def issue(
        self,
        grant_id: str,
        *,
        approval_id: str,
        mission_id: str,
        ttl_seconds: float = 60.0,
    ) -> Grant:
        approval = self._approvals.get(approval_id)
        if approval is None:
            raise GrantError("APPROVAL_NOT_FOUND", "approval has not been recorded")
        if approval.status != "APPROVED":
            raise GrantError("APPROVAL_NOT_APPROVED", f"approval status is {approval.status}")
        now = self._now()
        grant = Grant(
            grant_id=grant_id,
            approval_id=approval_id,
            mission_id=mission_id,
            intent_digest=approval.intent_digest,
            issued_at=now,
            expires_at=now + ttl_seconds,
        )
        self._grants[grant_id] = grant
        return grant

    def claim(
        self,
        grant_id: str,
        *,
        current_intent_digest: str,
        mission_id: str | None = None,
    ) -> Grant:
        grant = self._grants.get(grant_id)
        if grant is None:
            raise GrantError("GRANT_NOT_FOUND", "grant has not been issued")
        if grant.status != GrantStatus.ISSUED:
            raise GrantError("GRANT_ALREADY_USED", f"grant status is {grant.status}")
        if self._now() >= grant.expires_at:
            grant.status = GrantStatus.EXPIRED
            raise GrantError("GRANT_EXPIRED", "grant has expired")
        if mission_id is not None and mission_id != grant.mission_id:
            raise GrantError("MISSION_MISMATCH", "grant was issued for a different mission")
        if current_intent_digest != grant.intent_digest:
            raise GrantError("INTENT_CHANGED", "approved intent no longer matches the live intent")
        grant.status = GrantStatus.CLAIMED
        return grant

    def get(self, grant_id: str) -> Grant | None:
        return self._grants.get(grant_id)
