"""Database-native owner-scoped pgvector similarity search."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models.document import Document, DocumentStatus
from backend.app.models.document_chunk import DocumentChunk


@dataclass(frozen=True, slots=True)
class SearchHit:
    """Internal typed result returned by the vector query."""

    chunk: DocumentChunk
    document_name: str
    score: float


async def search_chunks(
    session: AsyncSession,
    *,
    owner_id: UUID,
    query_vector: list[float],
    top_k: int,
    score_threshold: float,
    thread_id: UUID | None = None,
    metadata: dict[str, Any] | None = None,
) -> list[SearchHit]:
    """Rank chunks in PostgreSQL after applying tenant and optional scope filters."""
    distance = DocumentChunk.embedding.cosine_distance(query_vector)
    score = (1 - distance).label("similarity_score")
    statement = (
        select(DocumentChunk, Document.display_name, score)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            DocumentChunk.owner_id == owner_id,
            Document.owner_id == owner_id,
            Document.status == DocumentStatus.COMPLETED,
            distance <= 1 - score_threshold,
        )
        .order_by(distance)
        .limit(top_k)
    )
    if thread_id is not None:
        statement = statement.where(DocumentChunk.thread_id == thread_id)
    if metadata:
        statement = statement.where(DocumentChunk.metadata_json.contains(metadata))

    rows = (await session.execute(statement)).all()
    seen: set[UUID] = set()
    hits: list[SearchHit] = []
    for chunk, document_name, similarity_score in rows:
        if chunk.id in seen:
            continue
        seen.add(chunk.id)
        hits.append(
            SearchHit(chunk, str(document_name), max(0.0, min(1.0, float(similarity_score))))
        )
    return hits
