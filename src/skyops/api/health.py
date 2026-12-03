from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from skyops.core.config import get_settings
from skyops.core.errors import AppError, ErrorCode
from skyops.db.session import get_db_session

router = APIRouter()


@router.get("/live")
async def live() -> dict[str, str]:
    settings = get_settings()
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
    }


@router.get("/ready")
async def ready(session: Annotated[AsyncSession, Depends(get_db_session)]) -> dict[str, str]:
    try:
        await session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise AppError(
            ErrorCode.DEPENDENCY_UNAVAILABLE,
            "数据库暂不可用，服务尚未就绪。",
            503,
        ) from exc
    return {"status": "ready", "database": "ok"}
