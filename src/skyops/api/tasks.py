from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from skyops.api.deps import get_current_principal
from skyops.core.errors import AppError, ErrorCode
from skyops.db.session import get_db_session
from skyops.security.rbac import Principal
from skyops.services.task_service import ServiceError, TaskService

router = APIRouter(prefix="/api/tasks", tags=["tasks"])

SessionDep = Annotated[AsyncSession, Depends(get_db_session)]
PrincipalDep = Annotated[Principal, Depends(get_current_principal)]


class CreateTaskRequest(BaseModel):
    asset_id: str = Field(min_length=1, max_length=64)
    goal: str = Field(min_length=1, max_length=2000)
    requester_id: str = Field(min_length=1, max_length=128)
    idempotency_key: str = Field(min_length=1, max_length=128)


class TaskResponse(BaseModel):
    task_id: str
    asset_id: str
    goal: str
    requester_id: str
    state: str
    version: int


class EventResponse(BaseModel):
    event_id: str
    seq: int
    event_type: str
    actor: str
    payload: dict[str, Any]


def _to_response(record) -> TaskResponse:  # type: ignore[no-untyped-def]
    return TaskResponse(
        task_id=record.task_id,
        asset_id=record.asset_id,
        goal=record.goal,
        requester_id=record.requester_id,
        state=record.state,
        version=record.version,
    )


def _raise(err: ServiceError) -> AppError:
    code_map = {
        "NOT_FOUND": ErrorCode.NOT_FOUND,
        "CONFLICT": ErrorCode.CONFLICT,
        "VALIDATION_ERROR": ErrorCode.VALIDATION_ERROR,
        "OUTCOME_UNKNOWN": ErrorCode.OUTCOME_UNKNOWN,
        "APPROVAL_REQUIRED": ErrorCode.CONFLICT,
        "GRANT_ALREADY_USED": ErrorCode.CONFLICT,
        "GRANT_EXPIRED": ErrorCode.CONFLICT,
        "INTENT_CHANGED": ErrorCode.CONFLICT,
        "TASK_MISMATCH": ErrorCode.CONFLICT,
    }
    fallback = ErrorCode.CONFLICT if 400 <= err.status_code < 500 else ErrorCode.INTERNAL_ERROR
    return AppError(code_map.get(err.code, fallback), err.message, err.status_code)


@router.post("", status_code=201)
async def create_task(
    payload: CreateTaskRequest, session: SessionDep, principal: PrincipalDep
) -> TaskResponse:
    principal.require_scope("task:create")
    if principal.authenticated:
        payload = payload.model_copy(update={"requester_id": principal.subject})
    service = TaskService(session)
    try:
        record, created = await service.create_task(payload.model_dump())
    except ServiceError as err:
        raise _raise(err) from err
    response = _to_response(record)
    if not created:
        # FastAPI uses the decorator status; override via JSONResponse for replay.
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=200, content=response.model_dump())  # type: ignore[return-value]
    return response


@router.get("/{task_id}")
async def get_task(task_id: str, session: SessionDep, principal: PrincipalDep) -> TaskResponse:
    principal.require_scope("task:read")
    service = TaskService(session)
    try:
        record = await service.get_task(task_id)
        principal.require_task_access(record.requester_id)
    except ServiceError as err:
        raise _raise(err) from err
    return _to_response(record)


@router.get("/{task_id}/events")
async def list_events(
    task_id: str, session: SessionDep, principal: PrincipalDep
) -> list[EventResponse]:
    principal.require_scope("task:read")
    service = TaskService(session)
    try:
        record = await service.get_task(task_id)
        principal.require_task_access(record.requester_id)
        rows = await service.list_events(task_id)
    except ServiceError as err:
        raise _raise(err) from err
    return [
        EventResponse(
            event_id=r.event_id,
            seq=r.seq,
            event_type=r.event_type,
            actor=r.actor,
            payload=r.payload,
        )
        for r in rows
    ]


@router.post("/{task_id}/cancel")
async def cancel_task(task_id: str, session: SessionDep, principal: PrincipalDep) -> TaskResponse:
    principal.require_scope("task:cancel")
    service = TaskService(session)
    try:
        current = await service.get_task(task_id)
        principal.require_task_access(current.requester_id)
        record = await service.cancel(task_id)
    except ServiceError as err:
        raise _raise(err) from err
    return _to_response(record)


@router.post("/{task_id}/execute")
async def execute_task(
    task_id: str,
    session: SessionDep,
    principal: PrincipalDep,
    fault: str | None = Query(
        default=None,
        pattern="^(drop_next_command|duplicate_receipt|delay_receipt_ticks|reject_next_command)$",
    ),
    approval_id: str | None = Query(default=None),
) -> dict[str, Any]:
    principal.require_scope("task:execute")
    service = TaskService(session)
    try:
        current = await service.get_task(task_id)
        principal.require_task_access(current.requester_id)
        result = await service.execute(task_id, fault=fault, approval_id=approval_id)
    except ServiceError as err:
        raise _raise(err) from err
    return result.to_dict()
