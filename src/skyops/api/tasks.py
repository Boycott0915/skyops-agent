from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from skyops.core.errors import AppError, ErrorCode
from skyops.db.session import get_db_session
from skyops.services.task_service import ServiceError, TaskService

router = APIRouter(prefix="/api/tasks", tags=["tasks"])

SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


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
    }
    return AppError(code_map.get(err.code, ErrorCode.INTERNAL_ERROR), err.message, err.status_code)


@router.post("", status_code=201)
async def create_task(payload: CreateTaskRequest, session: SessionDep) -> TaskResponse:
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
async def get_task(task_id: str, session: SessionDep) -> TaskResponse:
    service = TaskService(session)
    try:
        record = await service.get_task(task_id)
    except ServiceError as err:
        raise _raise(err) from err
    return _to_response(record)


@router.get("/{task_id}/events")
async def list_events(task_id: str, session: SessionDep) -> list[EventResponse]:
    service = TaskService(session)
    try:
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
async def cancel_task(task_id: str, session: SessionDep) -> TaskResponse:
    service = TaskService(session)
    try:
        record = await service.cancel(task_id)
    except ServiceError as err:
        raise _raise(err) from err
    return _to_response(record)


@router.post("/{task_id}/execute")
async def execute_task(
    task_id: str,
    session: SessionDep,
    fault: str | None = Query(
        default=None,
        pattern="^(drop_next_command|duplicate_receipt|delay_receipt_ticks|reject_next_command)$",
    ),
) -> dict[str, Any]:
    service = TaskService(session)
    try:
        result = await service.execute(task_id, fault=fault)
    except ServiceError as err:
        raise _raise(err) from err
    return result.to_dict()
