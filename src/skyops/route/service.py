from __future__ import annotations

from dataclasses import dataclass

from shapely import LineString

from skyops.route.geo import GeofenceStore, Point
from skyops.route.planner import ConstrainedRoutePlanner, PlanResult


@dataclass(frozen=True)
class RouteValidation:
    valid: bool
    reasons: tuple[str, ...]


class RouteService:
    def __init__(
        self, geofences: GeofenceStore, planner: ConstrainedRoutePlanner | None = None
    ) -> None:
        self.geofences = geofences
        self.planner = planner or ConstrainedRoutePlanner()

    async def plan(self, points: list[Point], max_distance_m: float | None = None) -> PlanResult:
        zones = await self.geofences.active()
        return self.planner.plan(points, zones, max_distance_m=max_distance_m)

    async def validate(
        self, plan: PlanResult, max_distance_m: float | None = None
    ) -> RouteValidation:
        # Always use current geofences; a cached plan may have become invalid.
        zones = await self.geofences.active()
        reasons: list[str] = []
        if max_distance_m is not None and plan.distance_m > max_distance_m:
            reasons.append("DISTANCE_BUDGET_EXCEEDED")
        legs = plan.legs or [
            list(pair) for pair in zip(plan.waypoints, plan.waypoints[1:], strict=False)
        ]
        for leg in legs:
            for start, end in zip(leg, leg[1:], strict=False):
                segment = LineString([(start.x, start.y), (end.x, end.y)])
                if any(segment.intersects(zone.polygon) for zone in zones):
                    reasons.append("GEOFENCE_VIOLATION")
        return RouteValidation(not reasons, tuple(dict.fromkeys(reasons)))
