import pytest
from httpx import ASGITransport, AsyncClient

from skyops.db.session import get_db_session
from skyops.main import app

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_live_health() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health/live")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["service"] == "SkyOps Agent"
    assert response.headers["x-request-id"]


@pytest.mark.asyncio
async def test_ready_health_uses_database_probe() -> None:
    class SuccessfulSession:
        async def execute(self, statement):  # type: ignore[no-untyped-def]
            return None

    async def successful_session():  # type: ignore[no-untyped-def]
        yield SuccessfulSession()

    app.dependency_overrides[get_db_session] = successful_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/health/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ready", "database": "ok"}
    finally:
        app.dependency_overrides.clear()
