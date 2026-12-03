from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from skyops.knowledge.graph import GraphPath
from skyops.knowledge.vector import DocumentMatch


@dataclass
class EvidenceCandidate:
    candidate_id: str
    text: str
    kind: str
    source: str
    score: float
    source_ids: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class Reranker(Protocol):
    def rerank(
        self, query: str, candidates: list[EvidenceCandidate]
    ) -> list[EvidenceCandidate]: ...


class LexicalReranker:
    """Small transparent reranker baseline; not a cross-encoder."""

    def rerank(self, query: str, candidates: list[EvidenceCandidate]) -> list[EvidenceCandidate]:
        terms = set(query.lower().split())
        for candidate in candidates:
            words = set(candidate.text.lower().split())
            overlap = len(terms & words) / max(1, len(terms))
            candidate.score += overlap * 0.1
            candidate.metadata["reranker"] = "lexical-baseline.v1"
        return sorted(candidates, key=lambda c: c.score, reverse=True)


def rrf_merge(
    groups: list[list[EvidenceCandidate]], *, k: int = 60, limit: int = 10
) -> list[EvidenceCandidate]:
    """Reciprocal Rank Fusion by rank, never by incomparable raw scores."""
    merged: dict[str, EvidenceCandidate] = {}
    for group in groups:
        for rank, candidate in enumerate(group, start=1):
            item = merged.get(candidate.candidate_id)
            if item is None:
                item = EvidenceCandidate(
                    candidate.candidate_id,
                    candidate.text,
                    candidate.kind,
                    candidate.source,
                    0.0,
                    list(candidate.source_ids),
                    dict(candidate.metadata),
                )
                merged[item.candidate_id] = item
            item.score += 1.0 / (k + rank)
    return sorted(merged.values(), key=lambda c: c.score, reverse=True)[:limit]


def graph_candidates(paths: list[GraphPath]) -> list[EvidenceCandidate]:
    result = []
    for path in paths:
        text = " -> ".join(path.node_ids) + " | " + ",".join(path.relation_kinds)
        result.append(
            EvidenceCandidate(
                candidate_id="graph:" + ">".join(path.node_ids),
                text=text,
                kind="graph_path",
                source="neo4j" if path.source == "graph" else path.source,
                score=0.0,
                source_ids=list(path.node_ids),
            )
        )
    return result


def vector_candidates(matches: list[DocumentMatch]) -> list[EvidenceCandidate]:
    return [
        EvidenceCandidate(
            match.document.document_id,
            match.document.content,
            "text_chunk",
            match.document.source,
            0.0,
            [match.document.document_id],
            {"vector_score": match.score},
        )
        for match in matches
    ]
