from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from shapely import Polygon, wkt
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


@dataclass(frozen=True)
class Point:
    x: float
    y: float
    asset_id: str | None = None


@dataclass(frozen=True)
class Geofence:
    zone_id: str
    polygon: Polygon
    active: bool = True


class GeofenceStore(Protocol):
    async def active(self) -> list[Geofence]: ...


class InMemoryGeofenceStore:
    def __init__(self, zones: list[Geofence] | None = None) -> None:
        self.zones = zones or []

    async def active(self) -> list[Geofence]:
        return [zone for zone in self.zones if zone.active]


class PostGISRouteStore:
    """PostGIS store for local planar demo coordinates (SRID 0, not WGS84)."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def setup(self) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
            await conn.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS route_geofences ("
                    "zone_id text PRIMARY KEY, active boolean NOT NULL, "
                    "geom geometry(Polygon, 0) NOT NULL)"
                )
            )
            await conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_route_geofences_geom "
                    "ON route_geofences USING GIST (geom)"
                )
            )

    async def upsert(self, zone: Geofence) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO route_geofences(zone_id, active, geom) "
                    "VALUES (:id, :active, ST_GeomFromText(:wkt, 0)) "
                    "ON CONFLICT (zone_id) DO UPDATE SET active=EXCLUDED.active, geom=EXCLUDED.geom"
                ),
                {"id": zone.zone_id, "active": zone.active, "wkt": wkt.dumps(zone.polygon)},
            )

    async def active(self) -> list[Geofence]:
        async with self.engine.connect() as conn:
            rows = (
                await conn.execute(
                    text("SELECT zone_id, ST_AsText(geom) AS wkt FROM route_geofences WHERE active")
                )
            ).all()
        return [Geofence(row.zone_id, wkt.loads(row.wkt)) for row in rows]

    async def intersects(self, start: Point, end: Point) -> bool:
        async with self.engine.connect() as conn:
            value = await conn.scalar(
                text(
                    "SELECT EXISTS("
                    "SELECT 1 FROM route_geofences WHERE active AND "
                    "ST_Intersects(geom, ST_MakeLine("
                    "ST_MakePoint(:x0, :y0), ST_MakePoint(:x1, :y1))))"
                ),
                {"x0": start.x, "y0": start.y, "x1": end.x, "y1": end.y},
            )
        return bool(value)
