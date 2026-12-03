import asyncio
from urllib.parse import urlsplit

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from testcontainers.community.neo4j import Neo4jContainer
from testcontainers.community.postgres import PostgresContainer

from skyops.knowledge.graph import GraphEdge, GraphNode, Neo4jGraphStore
from skyops.knowledge.vector import Document, PgVectorStore

pytestmark = pytest.mark.integration


def test_neo4j_real_multi_hop_query() -> None:
    with Neo4jContainer(image="neo4j:5.26", password="test-only-password") as container:
        parsed = urlsplit(container.get_connection_url())
        store = Neo4jGraphStore(
            f"bolt://{parsed.hostname}:{parsed.port}",
            parsed.username or "neo4j",
            parsed.password or "test-only-password",
        )

        async def scenario() -> None:
            try:
                await store.setup()
                await store.add_node(GraphNode("asset-1", "asset", "PUMP-DEMO-001"))
                await store.add_node(GraphNode("component-belt", "component", "Belt"))
                await store.add_node(GraphNode("wo-1", "workorder", "Belt replaced"))
                await store.add_edge(GraphEdge("asset-1", "component-belt", "HAS_COMPONENT"))
                await store.add_edge(GraphEdge("component-belt", "wo-1", "RELATED_TO"))
                paths = await store.related("asset-1", depth=2)
                assert any("wo-1" in path.node_ids for path in paths)
                assert all(len(path.relation_kinds) <= 2 for path in paths)
            finally:
                await store.close()

        asyncio.run(scenario())


def test_pgvector_real_similarity_search() -> None:
    with PostgresContainer("pgvector/pgvector:pg17") as postgres:
        url = postgres.get_connection_url().replace(
            "postgresql+psycopg2://", "postgresql+asyncpg://"
        )
        engine = create_async_engine(url)
        store = PgVectorStore(engine)

        async def scenario() -> None:
            try:
                await store.setup()
                await store.add(Document("belt", "belt inspection checklist", "manual"))
                await store.add(Document("gearbox", "gearbox leak assessment", "manual"))
                matches = await store.search("belt inspection", limit=2)
                assert len(matches) == 2
                assert matches[0].document.document_id == "belt"
                assert 0.0 <= matches[0].score <= 1.0
            finally:
                await engine.dispose()

        asyncio.run(scenario())
