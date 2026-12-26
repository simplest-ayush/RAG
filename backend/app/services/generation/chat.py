"""The RAG workflow: rewrite, retrieve, generate, validate citations, remember."""

import logging
import time
import uuid
from dataclasses import dataclass

from app.models.domain import PaperSource, RetrievalResult, RetrievedPassage, TokenUsage
from app.services.feedback.service import FeedbackService
from app.services.generation.citations import resolve_citations
from app.services.generation.llm import OpenAIService
from app.services.generation.prompts import NOT_FOUND, answer_messages, rewrite_messages
from app.services.memory.conversation import ConversationMemory
from app.services.retrieval.retriever import Retriever

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChatAnswer:
    answer_id: str
    session_id: str
    answer: str
    answer_found: bool
    cited: list[RetrievedPassage]
    retrieval: RetrievalResult
    history_used: int
    feedback_used: int
    invalid_citations_removed: int
    truncated: bool
    llm_called: bool
    usage: TokenUsage
    estimated_cost_usd: float | None
    latency_ms: int


class ChatService:
    def __init__(
        self,
        papers: tuple[PaperSource, ...],
        retriever: Retriever,
        llm: OpenAIService,
        memory: ConversationMemory,
        feedback: FeedbackService,
    ):
        self._papers = papers
        self._retriever = retriever
        self._llm = llm
        self._memory = memory
        self._feedback = feedback

    def ask(self, session_id: str, question: str, top_k: int | None = None) -> ChatAnswer:
        started = time.perf_counter()
        self._llm.require_configured()
        history = self._memory.recent(session_id)
        feedback = self._feedback.active(session_id)
        usage = TokenUsage()

        search_query = question
        if history:
            rewrite = self._llm.complete(rewrite_messages(question, history), max_tokens=200)
            search_query, usage = rewrite.text, rewrite.usage

        retrieval = self._retriever.retrieve(search_query, top_k)

        # With no evidence and no conversation, there is nothing for the model to work with.
        llm_called = bool(retrieval.passages or history)
        truncated = False
        text = NOT_FOUND
        if llm_called:
            completion = self._llm.complete(
                answer_messages(question, retrieval.passages, history, feedback, self._papers)
            )
            text, truncated = completion.text, completion.truncated
            usage += completion.usage

        answer, cited, removed = resolve_citations(text, retrieval.passages)
        answer_id = str(uuid.uuid4())
        self._memory.add(session_id, answer_id, question, answer)
        latency = int((time.perf_counter() - started) * 1000)
        logger.info(
            "chat_answered",
            extra={
                "session_id": session_id,
                "passages": len(retrieval.passages),
                "cited": len(cited),
                "tokens": usage.total_tokens,
                "latency_ms": latency,
            },
        )
        return ChatAnswer(
            answer_id=answer_id,
            session_id=session_id,
            answer=answer,
            answer_found=not answer.startswith(NOT_FOUND),
            cited=cited,
            retrieval=retrieval,
            history_used=len(history),
            feedback_used=len(feedback),
            invalid_citations_removed=removed,
            truncated=truncated,
            llm_called=llm_called,
            usage=usage,
            estimated_cost_usd=self._llm.estimate_cost(usage),
            latency_ms=latency,
        )
