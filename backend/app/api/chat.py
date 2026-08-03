"""Authenticated agent conversation endpoints."""

from uuid import UUID

from fastapi import APIRouter

from backend.app.auth.dependencies import CurrentUserDep, SettingsDep
from backend.app.core.errors import ApplicationError
from backend.app.db.session import SessionDep
from backend.app.repositories.messages import list_messages
from backend.app.repositories.threads import get_thread
from backend.app.schemas.chat import ChatRequest, ChatResponse, MessagePublic, SourceCitation
from backend.app.services.chat import answer_question

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/{thread_id}", response_model=ChatResponse)
async def chat(
    thread_id: UUID,
    payload: ChatRequest,
    user: CurrentUserDep,
    settings: SettingsDep,
    session: SessionDep,
) -> ChatResponse:
    """Answer from documents scoped to one owned conversation."""
    if await get_thread(session, user.id, thread_id) is None:
        raise ApplicationError(404, "thread_not_found", "Conversation not found")
    question = payload.question.strip()
    if not question:
        raise ApplicationError(422, "invalid_question", "Question cannot be blank")
    try:
        message, state = await answer_question(
            session,
            owner_id=user.id,
            thread_id=thread_id,
            question=question,
            settings=settings,
        )
    except ValueError as exc:
        raise ApplicationError(503, "agent_unavailable", str(exc)) from exc
    await session.commit()
    return ChatResponse(
        thread_id=thread_id,
        message_id=message.id,
        answer=message.content,
        grounded=state["grounded"],
        sources=[SourceCitation.model_validate(source) for source in state["sources"]],
    )


@router.get("/{thread_id}/history", response_model=list[MessagePublic])
async def chat_history(
    thread_id: UUID, user: CurrentUserDep, session: SessionDep
) -> list[MessagePublic]:
    """Return chronological history for one owned conversation."""
    if await get_thread(session, user.id, thread_id) is None:
        raise ApplicationError(404, "thread_not_found", "Conversation not found")
    messages = await list_messages(session, user.id, thread_id)
    return [MessagePublic.model_validate(message) for message in messages]
