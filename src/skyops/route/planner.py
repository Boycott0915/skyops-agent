from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field

from shapely import LineString

from skyops.route.geo import Geofence, Point


class NoFeasibleRoute(Exception):
    pass


@dataclass(frozen=True)
class PlanResult:
    waypoints: list[Point]
    distance_m: float
    algorithm_version: str
    # Actual collision-free paths for each high-level leg, including detours.
    legs: list[list[Point]] = field(default_factory=list)


class AStarPlanner:
    """Bounded 8-neighbour A* over a local planar grid."""

    def __init__(self, cell_size: float = 10.0, max_nodes: int = 20000) -> None:
        self.cell_size = cell_size
        self.max_nodes = max_nodes

    def _blocked(self, a: Point, b: Point, zones: list[Geofence]) -> bool:
        segment = LineString([(a.x, a.y), (b.x, b.y)])
        return any(segment.intersects(zone.polygon) for zone in zones)

    def plan(self, start: Point, goal: Point, zones: list[Geofence]) -> list[Point]:
        if self._blocked(start, start, zones) or self._blocked(goal, goal, zones):
            raise NoFeasibleRoute("start or goal lies inside an active geofence")
        if start == goal:
            return [start, goal]
        if not self._blocked(start, goal, zones):
            return [start, goal]

        margin = self.cell_size * 5
        min_x = (
            min(start.x, goal.x, *(p[0] for z in zones for p in z.polygon.exterior.coords)) - margin
        )
        max_x = (
            max(start.x, goal.x, *(p[0] for z in zones for p in z.polygon.exterior.coords)) + margin
        )
        min_y = (
            min(start.y, goal.y, *(p[1] for z in zones for p in z.polygon.exterior.coords)) - margin
        )
        max_y = (
            max(start.y, goal.y, *(p[1] for z in zones for p in z.polygon.exterior.coords)) + margin
        )
        step = self.cell_size
        nx = max(2, int(math.ceil((max_x - min_x) / step)) + 1)
        ny = max(2, int(math.ceil((max_y - min_y) / step)) + 1)

        def node(p: Point) -> tuple[int, int]:
            return (
                min(nx - 1, max(0, round((p.x - min_x) / step))),
                min(ny - 1, max(0, round((p.y - min_y) / step))),
            )

        def point(node_xy: tuple[int, int]) -> Point:
            return Point(min_x + node_xy[0] * step, min_y + node_xy[1] * step)

        start_node, goal_node = node(start), node(goal)
        open_heap: list[tuple[float, float, tuple[int, int]]] = []
        heapq.heappush(open_heap, (0.0, 0.0, start_node))
        came_from: dict[tuple[int, int], tuple[int, int]] = {}
        g_score = {start_node: 0.0}
        closed: set[tuple[int, int]] = set()
        visited = 0
        directions = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if (dx, dy) != (0, 0)]

        while open_heap and visited < self.max_nodes:
            _, current_cost, current = heapq.heappop(open_heap)
            if current in closed:
                continue
            closed.add(current)
            visited += 1
            if current == goal_node:
                path = [current]
                while current in came_from:
                    current = came_from[current]
                    path.append(current)
                path.reverse()
                return [point(n) for n in path]
            for dx, dy in directions:
                neighbor = (current[0] + dx, current[1] + dy)
                if not (0 <= neighbor[0] < nx and 0 <= neighbor[1] < ny):
                    continue
                if neighbor in closed:
                    continue
                a, b = point(current), point(neighbor)
                if self._blocked(a, b, zones):
                    continue
                tentative = current_cost + math.hypot(dx, dy) * step
                if tentative >= g_score.get(neighbor, math.inf):
                    continue
                came_from[neighbor] = current
                g_score[neighbor] = tentative
                heuristic = (
                    math.hypot(goal_node[0] - neighbor[0], goal_node[1] - neighbor[1]) * step
                )
                heapq.heappush(open_heap, (tentative + heuristic, tentative, neighbor))
        raise NoFeasibleRoute("no collision-free path within the search budget")


def path_distance(path: list[Point]) -> float:
    return sum(math.hypot(b.x - a.x, b.y - a.y) for a, b in zip(path, path[1:], strict=False))


class ConstrainedRoutePlanner:
    def __init__(self, astar: AStarPlanner | None = None) -> None:
        self.astar = astar or AStarPlanner()

    def _leg(self, start: Point, end: Point, zones: list[Geofence]) -> float:
        return path_distance(self.astar.plan(start, end, zones))

    def _matrix(self, points: list[Point], zones: list[Geofence]) -> list[list[int]]:
        result: list[list[int]] = []
        for source in points:
            row = []
            for target in points:
                row.append(0 if source == target else round(self._leg(source, target, zones)))
            result.append(row)
        return result

    def _with_legs(self, ordered: list[Point], zones: list[Geofence], version: str) -> PlanResult:
        legs = [self.astar.plan(a, b, zones) for a, b in zip(ordered, ordered[1:], strict=False)]
        return PlanResult(ordered, sum(path_distance(leg) for leg in legs), version, legs)

    def nearest_neighbor(self, points: list[Point], zones: list[Geofence]) -> PlanResult:
        if not points:
            raise NoFeasibleRoute("no waypoints")
        remaining = points[1:]
        ordered = [points[0]]
        while remaining:
            current = ordered[-1]
            nxt = min(remaining, key=lambda p: self._leg(current, p, zones))
            ordered.append(nxt)
            remaining.remove(nxt)
        return self._with_legs(ordered, zones, "nearest-neighbor+astar.v1")

    def plan(
        self, points: list[Point], zones: list[Geofence], max_distance_m: float | None = None
    ) -> PlanResult:
        if len(points) < 2:
            return PlanResult(points, 0.0, "astar+ortools.v1")
        matrix = self._matrix(points, zones)
        from ortools.constraint_solver import pywrapcp, routing_enums_pb2

        manager = pywrapcp.RoutingIndexManager(len(points), 1, 0)
        routing = pywrapcp.RoutingModel(manager)

        def cost(from_index: int, to_index: int) -> int:
            return int(matrix[manager.IndexToNode(from_index)][manager.IndexToNode(to_index)])

        callback = routing.RegisterTransitCallback(cost)
        routing.SetArcCostEvaluatorOfAllVehicles(callback)
        if max_distance_m is not None:
            routing.AddDimension(callback, 0, int(max_distance_m), True, "Distance")
            routing.GetDimensionOrDie("Distance").SetGlobalSpanCostCoefficient(100)
        params = pywrapcp.DefaultRoutingSearchParameters()
        params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
        params.time_limit.seconds = 2
        solution = routing.SolveWithParameters(params)
        if solution is None:
            raise NoFeasibleRoute("OR-Tools could not satisfy route constraints")
        ordered: list[Point] = []
        index = routing.Start(0)
        while not routing.IsEnd(index):
            ordered.append(points[manager.IndexToNode(index)])
            index = solution.Value(routing.NextVar(index))
        distance = sum(self._leg(a, b, zones) for a, b in zip(ordered, ordered[1:], strict=False))
        if max_distance_m is not None and distance > max_distance_m:
            raise NoFeasibleRoute("computed route exceeds distance budget")
        return self._with_legs(ordered, zones, "astar+ortools.v1")
