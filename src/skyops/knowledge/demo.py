from __future__ import annotations

from skyops.demo.fixtures import load_fixtures
from skyops.knowledge.graph import GraphEdge, GraphNode, InMemoryGraphStore
from skyops.knowledge.vector import Document, InMemoryVectorStore


def _component_for(asset_type: str) -> list[tuple[str, str]]:
    if asset_type == "pumpjack":
        return [("belt", "Belt"), ("gearbox", "Gearbox"), ("guard", "Guard")]
    return [("tank_body", "Tank body"), ("valve", "Valve")]


async def seed_demo_knowledge() -> tuple[InMemoryGraphStore, InMemoryVectorStore]:
    graph = InMemoryGraphStore()
    vector = InMemoryVectorStore()
    fixtures = load_fixtures()

    for site in fixtures["sites"]:
        await graph.add_node(GraphNode(site["site_id"], "site", site["name"]))

    for asset in fixtures["assets"]:
        asset_id = asset["asset_id"]
        await graph.add_node(
            GraphNode(
                asset_id,
                "asset",
                asset["serial_no"],
                {
                    "site_id": asset["site_id"],
                    "asset_type": asset["asset_type"],
                    "status": asset["status"],
                },
            )
        )
        await graph.add_edge(GraphEdge(asset["site_id"], asset_id, "HAS_ASSET"))
        for component_id, label in _component_for(asset["asset_type"]):
            node_id = f"component:{component_id}"
            await graph.add_node(GraphNode(node_id, "component", label))
            await graph.add_edge(GraphEdge(asset_id, node_id, "HAS_COMPONENT"))

    for defect_id, label, component in (
        ("defect:belt_fraying", "Belt fraying", "component:belt"),
        ("defect:gearbox_leak", "Gearbox leak", "component:gearbox"),
    ):
        await graph.add_node(GraphNode(defect_id, "defect", label))
        await graph.add_edge(GraphEdge(component, defect_id, "HAS_DEFECT"))

    for workorder in fixtures["historical_workorders"]:
        node_id = workorder["workorder_id"]
        await graph.add_node(
            GraphNode(node_id, "workorder", workorder["summary"], {"status": workorder["status"]})
        )
        await graph.add_edge(GraphEdge(node_id, workorder["asset_id"], "RELATED_TO"))
        if "belt" in workorder["summary"].lower():
            await graph.add_edge(GraphEdge(node_id, "defect:belt_fraying", "RESOLVED"))
        await vector.add(
            Document(
                node_id,
                workorder["summary"],
                "historical_workorder",
                {"asset_id": workorder["asset_id"]},
            )
        )

    for section in fixtures["manual_sections"]:
        node_id = section["section_id"]
        await graph.add_node(
            GraphNode(node_id, "manual", section["title"], {"version": section["version"]})
        )
        component = "component:belt" if "belt" in section["title"].lower() else "component:gearbox"
        await graph.add_edge(GraphEdge(node_id, component, "DESCRIBES"))
        await vector.add(
            Document(
                node_id,
                section["title"] + " " + section["content"],
                "manual",
                {"version": section["version"]},
            )
        )

    return graph, vector
