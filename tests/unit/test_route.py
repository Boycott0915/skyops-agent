import pytest
from shapely import LineString, Polygon

from skyops.route.geo import Geofence, InMemoryGeofenceStore, Point
from skyops.route.planner import AStarPlanner, ConstrainedRoutePlanner, NoFeasibleRoute
from skyops.route.service import RouteService

pytestmark = pytest.mark.unit


def _zone() -> Geofence:
    return Geofence("zone-1", Polygon([(50, -50), (150, -50), (150, 50), (50, 50)]))


def test_astar_detours_around_active_zone() -> None:
    planner = AStarPlanner(cell_size=10.0)
    path = planner.plan(Point(0, 0), Point(200, 0), [_zone()])
    assert len(path) > 2
    assert path[0].x == pytest.approx(0)
    assert path[-1].x == pytest.approx(200)
    for a, b in zip(path, path[1:], strict=False):
        assert not LineString([(a.x, a.y), (b.x, b.y)]).intersects(_zone().polygon)


def test_goal_inside_zone_is_unreachable() -> None:
    with pytest.raises(NoFeasibleRoute):
        AStarPlanner().plan(Point(0, 0), Point(100, 0), [_zone()])


def test_ortools_orders_all_points_and_preserves_detailed_legs() -> None:
    planner = ConstrainedRoutePlanner(AStarPlanner(cell_size=10.0))
    points = [Point(0, 0, "depot"), Point(0, 100, "a"), Point(200, 0, "b")]
    result = planner.plan(points, [])
    assert {p.asset_id for p in result.waypoints} == {"depot", "a", "b"}
    assert result.algorithm_version == "astar+ortools.v1"
    assert len(result.legs) == len(result.waypoints) - 1
    assert result.distance_m > 0


def test_ortools_is_not_worse_than_nearest_neighbor_on_fixture() -> None:
    planner = ConstrainedRoutePlanner(AStarPlanner(cell_size=10.0))
    points = [Point(0, 0, "depot"), Point(0, 100, "a"), Point(200, 0, "b"), Point(-100, 0, "c")]
    optimized = planner.plan(points, [])
    baseline = planner.nearest_neighbor(points, [])
    assert optimized.distance_m <= baseline.distance_m + 1e-6


def test_dynamic_geofence_invalidates_existing_plan() -> None:
    store = InMemoryGeofenceStore([])
    service = RouteService(store)
    import asyncio

    async def scenario() -> None:
        plan = await service.plan([Point(0, 0), Point(200, 0)])
        assert (await service.validate(plan)).valid is True
        store.zones.append(_zone())
        report = await service.validate(plan)
        assert report.valid is False
        assert "GEOFENCE_VIOLATION" in report.reasons

    asyncio.run(scenario())


def test_distance_budget_is_enforced() -> None:
    planner = ConstrainedRoutePlanner()
    with pytest.raises(NoFeasibleRoute):
        planner.plan([Point(0, 0), Point(1000, 0)], [], max_distance_m=100)
