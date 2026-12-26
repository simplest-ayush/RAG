"""Chat, conversation history and feedback routes."""

from uuid import UUID, uuid4

from fastapi import APIRouter

from app.api.deps import ServicesDep
from app.models.domain import RetrievedPassage
from app.schemas.api import (
    ChatRequest,
    ChatResponse,
    ClearResponse,
    FeedbackRequest,
    FeedbackResponse,
    HistoryItem,
    HistoryResponse,
    Passage,
    RetrievalMetadata,
    Source,
    UsageInfo,
)
from app.services.generation.chat import ChatAnswer

router = APIRouter(tags=["chat"])


# Routes are plain functions: FastAPI runs them in worker threads, so slow model calls do not
# block the event loop.
@router.post("/chat", response_model=ChatResponse)
def chat(body: ChatRequest, services: ServicesDep):
    session_id = str(body.session_id or uuid4())
    result = services.chat.ask(session_id, body.question, body.top_k)
    return _to_response(result, services.llm.model)


@router.get("/chat/{session_id}/history", response_model=HistoryResponse)
def history(session_id: UUID, services: ServicesDep):
    items = services.memory.recent(str(session_id))
    return HistoryResponse(
        session_id=str(session_id),
        max_interactions=services.memory.max_interactions,
        interactions=[HistoryItem(**vars(i)) for i in items],
    )


@router.delete("/chat/{session_id}/history", response_model=ClearResponse)
def clear_history(session_id: UUID, services: ServicesDep):
    removed = services.memory.clear(str(session_id))
    return ClearResponse(session_id=str(session_id), removed=removed)


@router.post("/feedback", response_model=FeedbackResponse, tags=["feedback"])
def feedback(body: FeedbackRequest, services: ServicesDep):
    item = services.feedback.submit(
        str(body.session_id), str(body.answer_id), body.helpful, body.comment
    )
    return FeedbackResponse(**vars(item))


def _source_fields(passage: RetrievedPassage) -> dict:
    chunk = passage.chunk
    return {
        "number": passage.rank,
        "chunk_id": chunk.chunk_id,
        "document_id": chunk.document_id,
        "document_title": chunk.document_title,
        "source_url": chunk.source_url,
        "page_number": chunk.page_number,
    }


def _to_response(result: ChatAnswer, model: str) -> ChatResponse:
    cited = {p.rank for p in result.cited}
    retrieval = result.retrieval
    return ChatResponse(
        answer_id=result.answer_id,
        session_id=result.session_id,
        answer=result.answer,
        answer_found=result.answer_found,
        truncated=result.truncated,
        sources=[Source(**_source_fields(p)) for p in result.cited],
        page_numbers=sorted({p.chunk.page_number for p in result.cited}),
        retrieved_passages=[
            Passage(
                **_source_fields(p),
                score=round(p.score, 4),
                text=p.chunk.chunk_text,
                cited=p.rank in cited,
            )
            for p in retrieval.passages
        ],
        retrieval_metadata=RetrievalMetadata(
            search_query=retrieval.search_query,
            top_k=retrieval.top_k,
            min_score=retrieval.min_score,
            best_score=retrieval.best_score,
            balanced_documents=retrieval.balanced_documents,
            history_used=result.history_used,
            feedback_used=result.feedback_used,
            invalid_citations_removed=result.invalid_citations_removed,
        ),
        usage=UsageInfo(
            model=model,
            llm_called=result.llm_called,
            prompt_tokens=result.usage.prompt_tokens,
            completion_tokens=result.usage.completion_tokens,
            estimated_cost_usd=result.estimated_cost_usd,
        ),
        latency_ms=result.latency_ms,
    )
