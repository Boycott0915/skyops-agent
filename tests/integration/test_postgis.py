import asyncio

import pytest
from shapely import Polygon
from sqlalchemy.ext.asyncio import create_async_engine
from testcontainers.community.postgres import PostgresContainer

from skyops.route.geo import Geofence, Point, PostGISRouteStore

pytestmark = pytest.mark.integration


def test_postgis_spatial_intersection_and_gist_index() -> None:
    with PostgresContainer("postgis/postgis:17-3.5") as postgres:
        url = postgres.get_connection_url().replace(
            "postgresql+psycopg2://", "postgresql+asyncpg://"
        )
        engine = create_async_engine(url)
        store = PostGISRouteStore(engine)
        zone = Geofence("zone-sql", Polygon([(50, -50), (150, -50), (150, 50), (50, 50)]))

        async def scenario() -> None:
            try:
                await store.setup()
                await store.upsert(zone)
                active = await store.active()
                assert len(active) == 1
                assert await store.intersects(Point(0, 0), Point(200, 0)) is True
                assert await store.intersects(Point(0, 100), Point(200, 100)) is False
            finally:
                await engine.dispose()

        asyncio.run(scenario())
