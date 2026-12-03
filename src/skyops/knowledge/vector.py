from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


class HashingEmbedder:
    """Deterministic offline embedding baseline, not a semantic model.

    It exists for reproducible tests. Production can replace it with an actual
    embedding provider without changing the vector-store interface.
    """

    def __init__(self, dimensions: int = 64) -> None:
        self.dimensions = dimensions

    def embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for token in text.lower().split():
            digest = hashlib.sha256(token.encode()).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[index] += sign
        norm = sum(v * v for v in vector) ** 0.5
        return [v / norm for v in vector] if norm else vector


@dataclass(frozen=True)
class Document:
    document_id: str
    content: str
    source: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DocumentMatch:
    document: Document
    score: float


class VectorStore(Protocol):
    async def add(self, document: Document) -> None: ...
    async def search(self, query: str, *, limit: int = 10) -> list[DocumentMatch]: ...


class InMemoryVectorStore:
    def __init__(self, embedder: HashingEmbedder | None = None) -> None:
        self.embedder = embedder or HashingEmbedder()
        self.items: dict[str, tuple[Document, list[float]]] = {}

    async def add(self, document: Document) -> None:
        self.items[document.document_id] = (document, self.embedder.embed(document.content))

    async def search(self, query: str, *, limit: int = 10) -> list[DocumentMatch]:
        query_vector = self.embedder.embed(query)
        matches = []
        for document, vector in self.items.values():
            score = sum(a * b for a, b in zip(query_vector, vector, strict=True))
            matches.append(DocumentMatch(document, score))
        return sorted(matches, key=lambda m: m.score, reverse=True)[:limit]


class PgVectorStore:
    """Real pgvector adapter. Requires the pgvector PostgreSQL extension."""

    def __init__(self, engine: AsyncEngine, embedder: HashingEmbedder | None = None) -> None:
        self.engine = engine
        self.embedder = embedder or HashingEmbedder()

    async def setup(self) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await conn.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS skyops_knowledge_documents ("
                    "id text PRIMARY KEY, content text NOT NULL, source text NOT NULL, "
                    "metadata jsonb NOT NULL DEFAULT '{}', embedding vector(64) NOT NULL)"
                )
            )

    async def add(self, document: Document) -> None:
        vector = self.embedder.embed(document.content)
        async with self.engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO skyops_knowledge_documents"
                    "(id, content, source, metadata, embedding) "
                    "VALUES (:id, :content, :source, :metadata, CAST(:embedding AS vector)) "
                    "ON CONFLICT (id) DO UPDATE SET content=EXCLUDED.content, "
                    "source=EXCLUDED.source, metadata=EXCLUDED.metadata, "
                    "embedding=EXCLUDED.embedding"
                ),
                {
                    "id": document.document_id,
                    "content": document.content,
                    "source": document.source,
                    "metadata": json.dumps(document.metadata),
                    "embedding": str(vector),
                },
            )

    async def search(self, query: str, *, limit: int = 10) -> list[DocumentMatch]:
        vector = self.embedder.embed(query)
        async with self.engine.connect() as conn:
            rows = (
                (
                    await conn.execute(
                        text(
                            "SELECT id, content, source, metadata, "
                            "embedding <=> CAST(:query AS vector) AS distance "
                            "FROM skyops_knowledge_documents ORDER BY distance LIMIT :limit"
                        ),
                        {"query": str(vector), "limit": limit},
                    )
                )
                .mappings()
                .all()
            )
        return [
            DocumentMatch(
                Document(row["id"], row["content"], row["source"], row["metadata"]),
                1.0 - float(row["distance"]),
            )
            for row in rows
        ]
