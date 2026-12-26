"""Request and response models for the REST API."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Comment = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody


class ChatRequest(BaseModel):
    question: Question
    session_id: UUID | None = Field(None, description="Omit to start a new conversation.")
    top_k: int | None = Field(None, ge=1, le=20)


class Source(BaseModel):
    number: int = Field(description="Citation number used in the answer.")
    chunk_id: str
    document_id: str
    document_title: str
    source_url: str
    page_number: int


class Passage(Source):
    score: float
    text: str
    cited: bool


class RetrievalMetadata(BaseModel):
    search_query: str
    top_k: int
    min_score: float
    best_score: float | None
    balanced_documents: list[str]
    history_used: int
    feedback_used: int
    invalid_citations_removed: int


class UsageInfo(BaseModel):
    model: str
    llm_called: bool
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float | None


class ChatResponse(BaseModel):
    answer_id: str
    session_id: str
    answer: str
    answer_found: bool
    truncated: bool
    sources: list[Source]
    page_numbers: list[int]
    retrieved_passages: list[Passage]
    retrieval_metadata: RetrievalMetadata
    usage: UsageInfo
    latency_ms: int


class HistoryItem(BaseModel):
    answer_id: str
    question: str
    answer: str
    created_at: str


class HistoryResponse(BaseModel):
    session_id: str
    max_interactions: int
    interactions: list[HistoryItem]


class ClearResponse(BaseModel):
    session_id: str
    removed: int


class FeedbackRequest(BaseModel):
    session_id: UUID
    answer_id: UUID
    helpful: bool
    comment: Comment = ""


class FeedbackResponse(BaseModel):
    answer_id: str
    helpful: bool
    comment: str
    updated_at: str


class DocumentInfo(BaseModel):
    document_id: str
    title: str
    short_name: str
    source_url: str
    status: Literal["pending", "completed", "failed"]
    page_count: int
    chunk_count: int
    indexed: bool
    error: str | None
    ingested_at: str | None


class JobStatus(BaseModel):
    state: Literal["idle", "running", "completed", "failed"]
    step: str | None = None
    error: str | None = None
    finished_at: str | None = None


class DocumentsResponse(BaseModel):
    documents: list[DocumentInfo]
    ingestion: JobStatus


class RebuildRequest(BaseModel):
    force_reembed: bool = Field(False, description="Also recompute embeddings of unchanged chunks.")


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class SystemStatus(BaseModel):
    backend: dict
    openai: dict
    vector_store: dict
    embedding_model: dict
    ingestion: dict
    memory: dict
    feedback: dict


class EvaluationRequest(BaseModel):
    mode: Literal["retrieval", "full"] = "full"


class EvaluationStarted(BaseModel):
    run_id: str


class EvaluationResults(BaseModel):
    questions: list[dict]
    progress: dict
    history: list[dict]
    run: dict | None
