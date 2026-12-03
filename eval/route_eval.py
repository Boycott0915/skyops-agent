"""Small deterministic route-tool baseline comparison; not a business benchmark."""

import json
from datetime import UTC, datetime
from pathlib import Path

from shapely import Polygon

from skyops.route.geo import Geofence, Point
from skyops.route.planner import ConstrainedRoutePlanner


def main() -> None:
    planner = ConstrainedRoutePlanner()
    zone = Geofence("demo-zone", Polygon([(40, -30), (60, -30), (60, 30), (40, 30)]))
    cases = [
        ("open", [Point(0, 0), Point(0, 100), Point(100, 0)], []),
        ("detour", [Point(0, 0), Point(0, 100), Point(100, 0)], [zone]),
    ]
    results = []
    for name, points, zones in cases:
        baseline = planner.nearest_neighbor(points, zones)
        optimized = planner.plan(points, zones)
        results.append(
            {
                "case": name,
                "baseline_distance_m": baseline.distance_m,
                "optimized_distance_m": optimized.distance_m,
                "optimized_not_worse": optimized.distance_m <= baseline.distance_m + 1e-6,
                "optimized_algorithm": optimized.algorithm_version,
                "detailed_legs": len(optimized.legs),
            }
        )
    report = {
        "schema_version": "skyops.route-tool-eval.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "results": results,
        "note": "Synthetic tool test only; not flight performance or a business KPI.",
    }
    output = Path("docs/reports/route-eval.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
