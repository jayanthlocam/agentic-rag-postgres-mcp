"""Bounded LangGraph workflow for owner-scoped grounded answers."""

import re
from typing import Any, Literal, TypedDict, cast
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.agents.providers import AnswerProvider
from backend.app.core.config import Settings
from backend.app.ingestion.embeddings import EmbeddingProvider, validate_embeddings
from backend.app.models.message import Message
from backend.app.retrieval.search import SearchHit, search_chunks

INSUFFICIENT_EVIDENCE = (
    "I could not find enough evidence in your indexed knowledge base to answer that. "
    "Try rephrasing the question or upload a relevant document."
)


class AgentState(TypedDict, total=False):
    """Mutable state passed between explicit answering stages."""

    query: str
    retrieval_query: str
    classification: Literal["conversation", "knowledge"]
    needs_retrieval: bool
    hits: list[SearchHit]
    retry_count: int
    answer: str
    grounded: bool
    sources: list[dict[str, Any]]


def classify_query(query: str) -> Literal["conversation", "knowledge"]:
    """Keep greetings out of retrieval while routing substantive requests to the KB."""
    normalized = re.sub(r"[^a-z\s]", "", query.casefold()).strip()
    conversational = {
        "hello",
        "hi",
        "hey",
        "good morning",
        "good afternoon",
        "good evening",
        "thanks",
        "thank you",
    }
    return "conversation" if normalized in conversational else "knowledge"


def rewrite_retrieval_query(query: str) -> str:
    """Remove common conversational framing before the single bounded retry."""
    rewritten = re.sub(
        r"^(please\s+)?(can|could|would)\s+you\s+(tell|explain|show)\s+(me\s+)?",
        "",
        query.strip(),
        flags=re.IGNORECASE,
    )
    rewritten = re.sub(
        r"^(what|where|when|who|how)\s+(is|are|was|were)\s+", "", rewritten, flags=re.IGNORECASE
    )
    return rewritten.strip(" ?.!") or query.strip()


def source_records(hits: list[SearchHit]) -> list[dict[str, Any]]:
    """Build citations exclusively from database-returned chunks."""
    return [
        {
            "document_id": str(hit.chunk.document_id),
            "document_name": hit.document_name,
            "page_number": hit.chunk.page_number,
            "chunk_id": str(hit.chunk.id),
            "chunk_index": hit.chunk.chunk_index,
            "score": round(hit.score, 4),
            "excerpt": hit.chunk.content[:600],
        }
        for hit in hits
    ]


def build_agent_workflow(
    *,
    session: AsyncSession,
    owner_id: UUID,
    thread_id: UUID,
    settings: Settings,
    embedding_provider: EmbeddingProvider,
    answer_provider: AnswerProvider,
    history: list[Message],
) -> Any:
    """Compile the retrieval, retry, generation, and citation-validation graph."""

    async def classify(state: AgentState) -> AgentState:
        return {"classification": classify_query(state["query"])}

    async def determine_retrieval(state: AgentState) -> AgentState:
        return {"needs_retrieval": state["classification"] == "knowledge"}

    def route_retrieval(state: AgentState) -> Literal["retrieve", "generate"]:
        return "retrieve" if state["needs_retrieval"] else "generate"

    async def retrieve(state: AgentState) -> AgentState:
        vectors = await embedding_provider.embed_documents([state["retrieval_query"]])
        validate_embeddings(vectors, 1, settings.embedding_dimension)
        hits = await search_chunks(
            session,
            owner_id=owner_id,
            query_vector=vectors[0],
            top_k=settings.retrieval_top_k,
            score_threshold=settings.retrieval_score_threshold,
            thread_id=thread_id,
            include_global=True,
        )
        return {"hits": hits}

    async def grade_context(state: AgentState) -> AgentState:
        return {"grounded": bool(state.get("hits"))}

    def route_context(state: AgentState) -> Literal["rewrite", "generate"]:
        if not state.get("hits") and state["retry_count"] < settings.agent_max_retrieval_retries:
            return "rewrite"
        return "generate"

    async def rewrite(state: AgentState) -> AgentState:
        return {
            "retrieval_query": rewrite_retrieval_query(state["query"]),
            "retry_count": state["retry_count"] + 1,
        }

    async def generate(state: AgentState) -> AgentState:
        if state["classification"] == "conversation":
            return {
                "answer": "Hello. Ask me a question about the documents in your knowledge base.",
                "grounded": False,
            }
        hits = state.get("hits", [])
        if not hits:
            return {"answer": INSUFFICIENT_EVIDENCE, "grounded": False}
        answer = await answer_provider.generate(state["query"], hits, history)
        return {"answer": answer, "grounded": True}

    async def validate_sources(state: AgentState) -> AgentState:
        hits = state.get("hits", []) if state.get("grounded") else []
        if state.get("grounded") and not hits:
            return {"answer": INSUFFICIENT_EVIDENCE, "grounded": False, "sources": []}
        return {"sources": source_records(hits)}

    graph = StateGraph(AgentState)
    graph.add_node("classify", classify)
    graph.add_node("determine_retrieval", determine_retrieval)
    graph.add_node("retrieve", retrieve)
    graph.add_node("grade_context", grade_context)
    graph.add_node("rewrite", rewrite)
    graph.add_node("generate", generate)
    graph.add_node("validate_sources", validate_sources)
    graph.add_edge(START, "classify")
    graph.add_edge("classify", "determine_retrieval")
    graph.add_conditional_edges("determine_retrieval", route_retrieval)
    graph.add_edge("retrieve", "grade_context")
    graph.add_conditional_edges("grade_context", route_context)
    graph.add_edge("rewrite", "retrieve")
    graph.add_edge("generate", "validate_sources")
    graph.add_edge("validate_sources", END)
    return graph.compile()


async def run_agent(
    *,
    session: AsyncSession,
    owner_id: UUID,
    thread_id: UUID,
    query: str,
    settings: Settings,
    embedding_provider: EmbeddingProvider,
    answer_provider: AnswerProvider,
    history: list[Message],
) -> AgentState:
    """Run one bounded agent turn and return its validated state."""
    workflow = build_agent_workflow(
        session=session,
        owner_id=owner_id,
        thread_id=thread_id,
        settings=settings,
        embedding_provider=embedding_provider,
        answer_provider=answer_provider,
        history=history,
    )
    result = await workflow.ainvoke(
        {
            "query": query,
            "retrieval_query": query,
            "hits": [],
            "retry_count": 0,
            "grounded": False,
            "sources": [],
        }
    )
    return cast(AgentState, result)
