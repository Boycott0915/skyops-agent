import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import SQLAlchemyError

from skyops.db.session import get_db_session
from skyops.main import app

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_dependency_error_has_stable_envelope() -> None:
    class BrokenSession:
        async def execute(self, statement):  # type: ignore[no-untyped-def]
            raise SQLAlchemyError("sensitive database detail")

    async def broken_session():  # type: ignore[no-untyped-def]
        yield BrokenSession()

    app.dependency_overrides[get_db_session] = broken_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/health/ready", headers={"x-request-id": "test-request"})
        assert response.status_code == 503
        body = response.json()["error"]
        assert body["code"] == "DEPENDENCY_UNAVAILABLE"
        assert body["request_id"] == "test-request"
        assert "sensitive database detail" not in response.text
    finally:
        app.dependency_overrides.clear()
