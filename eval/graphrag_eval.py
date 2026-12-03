"""Reproducible GraphRAG comparison on synthetic multi-hop questions."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from skyops.knowledge.demo import seed_demo_knowledge
from skyops.knowledge.fusion import graph_candidates, vector_candidates
from skyops.knowledge.service import GraphRAGService

ROOT = Path(__file__).resolve().parents[1]

QUESTIONS: list[dict[str, Any]] = [
    {
        "id": "belt-history",
        "asset_id": "ast_pump_0001",
        "query": "belt inspection history",
        "expected": ["man_pump_01", "wo_hist_0001", "component:belt"],
    },
    {
        "id": "gearbox-manual",
        "asset_id": "ast_pump_0001",
        "query": "gearbox leak manual",
        "expected": ["man_pump_02", "component:gearbox", "defect:gearbox_leak"],
    },
]


def _sources(candidates: Any) -> set[str]:
    result: set[str] = set()
    for candidate in candidates:
        result.update(candidate.source_ids)
    return result


async def evaluate_graphrag(output: Path) -> dict[str, Any]:
    graph, vector = await seed_demo_knowledge()
    service = GraphRAGService(graph, vector)
    rows = []
    totals = {"vector_only": [0, 0], "graph_only": [0, 0], "fused": [0, 0]}
    for question in QUESTIONS:
        graph_result = graph_candidates(await graph.related(question["asset_id"], depth=2))
        vector_result = vector_candidates(await vector.search(question["query"], limit=10))
        fused_result = await service.query(question["asset_id"], question["query"], limit=10)
        for name, candidates in (
            ("vector_only", vector_result),
            ("graph_only", graph_result),
            ("fused", fused_result),
        ):
            sources = _sources(candidates)
            hit = sum(1 for expected in question["expected"] if expected in sources)
            totals[name][0] += hit
            totals[name][1] += len(question["expected"])
            rows.append(
                {
                    "question_id": question["id"],
                    "mode": name,
                    "hits": hit,
                    "expected": len(question["expected"]),
                    "recall_at_10": hit / len(question["expected"]),
                    "source_ids": sorted(sources),
                }
            )
    summary = {
        name: {"hits": hit, "expected": expected, "recall_at_10": hit / expected}
        for name, (hit, expected) in totals.items()
    }
    report = {
        "schema_version": "skyops.graphrag-eval.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "dataset": "synthetic-demo-v1",
        "questions": len(QUESTIONS),
        "summary": summary,
        "results": rows,
        "notes": (
            "Hashing embeddings are an offline baseline, not a semantic model. "
            "No reference-project metrics are reused."
        ),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(report, ensure_ascii=False, indent=2)
    await asyncio.to_thread(output.write_text, content, encoding="utf-8")
    return report


def main() -> None:
    import asyncio

    report = asyncio.run(evaluate_graphrag(ROOT / "docs" / "reports" / "graphrag-eval.json"))
    print(json.dumps(report["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
