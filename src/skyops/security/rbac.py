from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from skyops.core.errors import AppError, ErrorCode

ROLE_SCOPES: dict[str, frozenset[str]] = {
    "inspector": frozenset(
        {
            "task:create",
            "task:read",
            "task:cancel",
            "task:execute",
            "asset:read",
            "knowledge:read",
            "route:write",
            "workorder:read",
            "workorder:write",
            "mission:simulate",
            "mission:write",
            "mission:read",
        }
    ),
    "reviewer": frozenset({"approval:write", "task:read:any", "trace:read"}),
    "operator": frozenset(
        {
            "task:read:any",
            "task:cancel",
            "task:execute",
            "trace:read",
            "workorder:read",
            "mission:read",
            "mission:simulate",
        }
    ),
    "admin": frozenset({"*"}),
}


@dataclass(frozen=True)
class Principal:
    subject: str
    roles: frozenset[str]
    scopes: frozenset[str]
    authenticated: bool = True

    @classmethod
    def from_claims(cls, claims: dict[str, Any]) -> Principal:
        roles = set(claims.get("roles", []))
        realm_access = claims.get("realm_access", {})
        if isinstance(realm_access, dict):
            roles.update(realm_access.get("roles", []))
        scopes = set(str(claims.get("scope", "")).split())
        raw_scp = claims.get("scp", [])
        if isinstance(raw_scp, list):
            scopes.update(str(x) for x in raw_scp)
        elif isinstance(raw_scp, str):
            scopes.update(raw_scp.split())
        scopes.update(*(ROLE_SCOPES.get(role, frozenset()) for role in roles))
        return cls(str(claims["sub"]), frozenset(roles), frozenset(scopes))

    @classmethod
    def local_development(cls) -> Principal:
        return cls("local-dev", frozenset({"admin"}), frozenset({"*"}), authenticated=False)

    def has_scope(self, required: str) -> bool:
        return "*" in self.scopes or required in self.scopes

    def require_scope(self, required: str) -> None:
        if not self.has_scope(required):
            raise AppError(ErrorCode.FORBIDDEN, "当前身份没有执行该操作的权限。", 403)

    def can_access_task(self, requester_id: str) -> bool:
        return self.has_scope("task:read:any") or self.subject == requester_id

    def require_task_access(self, requester_id: str) -> None:
        if not self.can_access_task(requester_id):
            raise AppError(ErrorCode.FORBIDDEN, "不能访问其他用户的任务。", 403)
