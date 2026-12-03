import os

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from skyops.db.base import Base
from skyops.observability.manifest import ManifestConflict, ManifestRepository, RunManifest

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def session():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    engine = create_async_engine(url.replace("postgresql://", "postgresql+asyncpg://", 1))
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


def _manifest(config: dict | None = None) -> RunManifest:  # type: ignore[type-arg]
    return RunManifest.create(
        run_id="run-db-1",
        code_version="abc",
        graph_version="v1",
        model="qwen-test",
        prompt_version="v1",
        tool_versions={"asset.get": "1"},
        policy_version="v1",
        data_snapshot="demo",
        config=config or {},
    )


@pytest.mark.asyncio
async def test_manifest_is_immutable_and_idempotent(session) -> None:
    repo = ManifestRepository(session)
    manifest = _manifest()
    assert await repo.save(manifest) is True
    assert await repo.save(manifest) is False
    stored = await repo.get(manifest.run_id)
    assert stored is not None
    assert stored.manifest_hash == manifest.content_hash
    with pytest.raises(ManifestConflict):
        await repo.save(_manifest({"region": "changed"}))
