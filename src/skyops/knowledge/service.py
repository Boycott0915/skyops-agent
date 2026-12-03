from __future__ import annotations

from skyops.knowledge.fusion import (
    EvidenceCandidate,
    LexicalReranker,
    Reranker,
    graph_candidates,
    rrf_merge,
    vector_candidates,
)
from skyops.knowledge.graph import GraphStore
from skyops.knowledge.vector import VectorStore


class GraphRAGService:
    def __init__(
        self,
        graph: GraphStore,
        vector: VectorStore,
        reranker: Reranker | None = None,
    ) -> None:
        self.graph = graph
        self.vector = vector
        self.reranker = reranker or LexicalReranker()

    async def query(
        self, asset_id: str, query: str, *, depth: int = 2, limit: int = 10
    ) -> list[EvidenceCandidate]:
        paths = await self.graph.related(asset_id, depth=depth, limit=limit)
        matches = await self.vector.search(query, limit=limit)
        merged = rrf_merge([graph_candidates(paths), vector_candidates(matches)], limit=limit)
        return self.reranker.rerank(query, merged)
