"""Transactional conversation orchestration."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.agents.providers import create_answer_provider
from backend.app.agents.workflow import AgentState, run_agent
from backend.app.core.config import Settings
from backend.app.ingestion.embeddings import create_embedding_provider
from backend.app.models.message import Message, MessageRole
from backend.app.repositories.messages import create_message, list_messages


async def answer_question(
    session: AsyncSession,
    *,
    owner_id: UUID,
    thread_id: UUID,
    question: str,
    settings: Settings,
) -> tuple[Message, AgentState]:
    """Persist a user turn, run the graph, and persist its validated response."""
    history = list(await list_messages(session, owner_id, thread_id))
    await create_message(
        session,
        thread_id=thread_id,
        owner_id=owner_id,
        role=MessageRole.USER,
        content=question,
    )
    state = await run_agent(
        session=session,
        owner_id=owner_id,
        thread_id=thread_id,
        query=question,
        settings=settings,
        embedding_provider=create_embedding_provider(settings),
        answer_provider=create_answer_provider(settings),
        history=history,
    )
    assistant = await create_message(
        session,
        thread_id=thread_id,
        owner_id=owner_id,
        role=MessageRole.ASSISTANT,
        content=state["answer"],
        sources=state["sources"],
    )
    return assistant, state
