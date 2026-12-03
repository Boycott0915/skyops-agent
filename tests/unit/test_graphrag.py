import asyncio

import pytest

from skyops.knowledge.demo import seed_demo_knowledge
from skyops.knowledge.fusion import EvidenceCandidate, rrf_merge
from skyops.knowledge.service import GraphRAGService

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_graph_supports_multi_hop_asset_defect_workorder_and_manual() -> None:
    graph, _ = await seed_demo_knowledge()
    paths = await graph.related("ast_pump_0001", depth=3)
    ids = {node for path in paths for node in path.node_ids}
    assert "component:belt" in ids
    assert "defect:belt_fraying" in ids
    assert "wo_hist_0001" in ids
    assert "man_pump_01" in ids
    assert all(1 <= len(path.relation_kinds) <= 3 for path in paths)


@pytest.mark.asyncio
async def test_graphrag_returns_fused_evidence_with_sources() -> None:
    graph, vector = await seed_demo_knowledge()
    service = GraphRAGService(graph, vector)
    results = await service.query("ast_pump_0001", "belt inspection history", depth=2, limit=10)
    assert results
    sources = {source for item in results for source in item.source_ids}
    assert "wo_hist_0001" in sources
    assert "man_pump_01" in sources
    assert all(item.metadata.get("reranker") == "lexical-baseline.v1" for item in results)


def test_rrf_combines_by_rank_not_raw_scores() -> None:
    a = EvidenceCandidate("shared", "shared", "text", "vector", 0.99, ["shared"])
    b = EvidenceCandidate("graph-only", "graph", "graph", "neo4j", 0.0, ["g"])
    shared_a = EvidenceCandidate("shared", "shared", "graph", "neo4j", 0.0, ["shared"])
    merged = rrf_merge([[a], [shared_a, b]], limit=10)
    shared = next(item for item in merged if item.candidate_id == "shared")
    assert shared.score == pytest.approx(1 / 61 + 1 / 61)
    assert shared.score > next(item for item in merged if item.candidate_id == "graph-only").score
    # The original vector score must not leak into the RRF score.
    assert shared.score < 0.1


def test_graph_cycles_are_bounded() -> None:
    graph, _ = asyncio.run(seed_demo_knowledge())
    paths = asyncio.run(graph.related("component:belt", depth=3))
    assert paths
    assert all(len(path.relation_kinds) <= 3 for path in paths)
    assert all(len(set(path.node_ids)) == len(path.node_ids) for path in paths)
