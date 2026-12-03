from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from skyops.api.deps import get_current_principal
from skyops.core.errors import AppError, ErrorCode
from skyops.db.session import get_db_session
from skyops.domain.grants import GrantError
from skyops.security.rbac import Principal
from skyops.services.approval_service import ApprovalService
from skyops.services.task_service import ServiceError, TaskService

router = APIRouter(prefix="/api", tags=["approvals"])
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]
PrincipalDep = Annotated[Principal, Depends(get_current_principal)]


class ApprovalRequestInput(BaseModel):
    route_version: int = Field(default=1, ge=1)


class DecisionInput(BaseModel):
    decision: Literal["APPROVE", "REJECT"]


class ClaimInput(BaseModel):
    task_id: str = Field(min_length=1, max_length=64)
    route_version: int = Field(default=1, ge=1)


def _intent(task: Any, route_version: int) -> dict[str, Any]:
    return {
        "task_id": task.task_id,
        "asset_id": task.asset_id,
        "goal": task.goal,
        "route_version": route_version,
    }


def _grant_error(exc: GrantError) -> AppError:
    if exc.code in {"SELF_APPROVAL_FORBIDDEN", "TASK_OWNERSHIP_MISMATCH"}:
        return AppError(ErrorCode.FORBIDDEN, exc.message, 403)
    if exc.code in {"APPROVAL_NOT_FOUND", "TASK_NOT_FOUND"}:
        return AppError(ErrorCode.NOT_FOUND, exc.message, 404)
    return AppError(ErrorCode.CONFLICT, exc.message, 409)


def _service_error(exc: ServiceError) -> AppError:
    return AppError(
        ErrorCode.NOT_FOUND if exc.code == "NOT_FOUND" else ErrorCode.CONFLICT,
        exc.message,
        exc.status_code,
    )


@router.post("/tasks/{task_id}/approval-requests", status_code=201)
async def request_approval(
    task_id: str, payload: ApprovalRequestInput, session: SessionDep, principal: PrincipalDep
) -> dict[str, Any]:
    try:
        task = await TaskService(session).get_task(task_id)
        principal.require_task_access(task.requester_id)
        approval = await ApprovalService(session).request(
            task_id, principal, _intent(task, payload.route_version)
        )
    except GrantError as exc:
        raise _grant_error(exc) from exc
    except ServiceError as exc:
        raise _service_error(exc) from exc
    return {
        "approval_id": approval.approval_id,
        "task_id": approval.task_id,
        "status": approval.status,
        "intent_digest": approval.intent_digest,
    }


@router.post("/approvals/{approval_id}/decision")
async def decide_approval(
    approval_id: str, payload: DecisionInput, session: SessionDep, principal: PrincipalDep
) -> dict[str, Any]:
    try:
        approval = await ApprovalService(session).decide(
            approval_id, principal, payload.decision == "APPROVE"
        )
    except GrantError as exc:
        raise _grant_error(exc) from exc
    return {"approval_id": approval.approval_id, "status": approval.status}


@router.post("/approvals/{approval_id}/claim")
async def claim_grant(
    approval_id: str, payload: ClaimInput, session: SessionDep, principal: PrincipalDep
) -> dict[str, Any]:
    try:
        task = await TaskService(session).get_task(payload.task_id)
        principal.require_task_access(task.requester_id)
        grant = await ApprovalService(session).issue_and_claim(
            approval_id,
            task_id=payload.task_id,
            current_intent=_intent(task, payload.route_version),
        )
    except GrantError as exc:
        raise _grant_error(exc) from exc
    except ServiceError as exc:
        raise _service_error(exc) from exc
    return {
        "grant_id": grant.grant_id,
        "approval_id": grant.approval_id,
        "task_id": grant.task_id,
        "status": grant.status,
    }
