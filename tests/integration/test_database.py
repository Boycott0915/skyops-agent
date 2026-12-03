import os

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from skyops.db.session import get_db_session
from skyops.main import app

pytestmark = pytest.mark.integration


def _sqlalchemy_dsn() -> str | None:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        return None
    return dsn.replace("postgresql://", "postgresql+asyncpg://", 1)


@pytest.mark.asyncio
async def test_ready_probe_and_migration_version_with_real_database() -> None:
    dsn = _sqlalchemy_dsn()
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured; real container verification is required")

    engine = create_async_engine(dsn, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def real_session():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = real_session
    try:
        async with (
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
            engine.connect() as connection,
        ):
            response = await client.get("/health/ready")
            assert response.status_code == 200
            assert response.json() == {"status": "ready", "database": "ok"}

            version = await connection.scalar(text("SELECT version_num FROM alembic_version"))
            assert version == "20261203_0003"
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
