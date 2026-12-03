from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class GraphNode:
    node_id: str
    kind: str
    label: str
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GraphEdge:
    source_id: str
    target_id: str
    kind: str
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GraphPath:
    node_ids: tuple[str, ...]
    relation_kinds: tuple[str, ...]
    source: str = "graph"


class GraphStore(Protocol):
    async def add_node(self, node: GraphNode) -> None: ...
    async def add_edge(self, edge: GraphEdge) -> None: ...
    async def related(
        self, node_id: str, *, depth: int = 2, limit: int = 50
    ) -> list[GraphPath]: ...
    async def close(self) -> None: ...


class InMemoryGraphStore:
    def __init__(self) -> None:
        self.nodes: dict[str, GraphNode] = {}
        self.edges: list[GraphEdge] = []

    async def add_node(self, node: GraphNode) -> None:
        self.nodes[node.node_id] = node

    async def add_edge(self, edge: GraphEdge) -> None:
        if edge not in self.edges:
            self.edges.append(edge)

    async def related(self, node_id: str, *, depth: int = 2, limit: int = 50) -> list[GraphPath]:
        depth = max(1, min(depth, 3))
        paths: list[GraphPath] = []
        queue: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = [(node_id, (node_id,), ())]
        while queue and len(paths) < limit:
            current, nodes, relations = queue.pop(0)
            if len(relations) >= depth:
                continue
            for edge in self.edges:
                if edge.source_id == current:
                    nxt, rel = edge.target_id, edge.kind
                elif edge.target_id == current:
                    nxt, rel = edge.source_id, edge.kind
                else:
                    continue
                if nxt in nodes:  # avoid cycles
                    continue
                next_nodes, next_relations = (*nodes, nxt), (*relations, rel)
                paths.append(GraphPath(next_nodes, next_relations))
                queue.append((nxt, next_nodes, next_relations))
        return paths[:limit]

    async def close(self) -> None:
        return None


class Neo4jGraphStore:
    """Small async Neo4j adapter with stable IDs and bounded path depth."""

    def __init__(self, uri: str, user: str, password: str) -> None:
        from neo4j import AsyncGraphDatabase

        self.driver = AsyncGraphDatabase.driver(uri, auth=(user, password))

    async def setup(self) -> None:
        async with self.driver.session() as session:
            await session.run(
                "CREATE CONSTRAINT skyops_node_id IF NOT EXISTS "
                "FOR (n:SkyNode) REQUIRE n.id IS UNIQUE"
            )

    async def add_node(self, node: GraphNode) -> None:
        async with self.driver.session() as session:
            await session.run(
                "MERGE (n:SkyNode {id: $id}) "
                "SET n.kind = $kind, n.label = $label, n += $properties",
                id=node.node_id,
                kind=node.kind,
                label=node.label,
                properties=node.properties,
            )

    async def add_edge(self, edge: GraphEdge) -> None:
        async with self.driver.session() as session:
            await session.run(
                "MATCH (a:SkyNode {id: $source}), (b:SkyNode {id: $target}) "
                "MERGE (a)-[r:REL {kind: $kind}]->(b) "
                "SET r += $properties",
                source=edge.source_id,
                target=edge.target_id,
                kind=edge.kind,
                properties=edge.properties,
            )

    async def related(self, node_id: str, *, depth: int = 2, limit: int = 50) -> list[GraphPath]:
        depth = max(1, min(int(depth), 3))
        limit = max(1, min(int(limit), 200))
        query = (
            f"MATCH path=(start:SkyNode {{id: $id}})-[*1..{depth}]-(other:SkyNode) "
            "RETURN [n IN nodes(path) | n.id] AS nodes, "
            "[r IN relationships(path) | r.kind] AS relations LIMIT $limit"
        )
        async with self.driver.session() as session:
            result = await session.run(query, id=node_id, limit=limit)
            rows = await result.data()
        return [GraphPath(tuple(row["nodes"]), tuple(row["relations"])) for row in rows]

    async def close(self) -> None:
        await self.driver.close()
