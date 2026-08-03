"""Agent routing and local retrieval behavior tests."""

import math

from backend.app.agents.workflow import classify_query, rewrite_retrieval_query
from backend.app.ingestion.embeddings import DeterministicEmbeddingProvider


def cosine(left: list[float], right: list[float]) -> float:
    """Compute cosine similarity for normalized test vectors."""
    return sum(a * b for a, b in zip(left, right, strict=True))


def test_query_classification_routes_greetings_without_retrieval() -> None:
    assert classify_query("Hello!") == "conversation"
    assert classify_query("What is the leave policy?") == "knowledge"


def test_rewrite_removes_conversational_framing() -> None:
    assert (
        rewrite_retrieval_query("Could you tell me what is the leave policy?") == "the leave policy"
    )


async def test_local_embeddings_preserve_lexical_similarity() -> None:
    provider = DeterministicEmbeddingProvider(dimension=128)
    query, relevant, unrelated = await provider.embed_documents(
        [
            "employee leave policy",
            "The employee leave policy allows twenty days.",
            "Database replication and network routing.",
        ]
    )

    assert math.isclose(cosine(query, query), 1.0)
    assert cosine(query, relevant) > cosine(query, unrelated)
