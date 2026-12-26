"""Health, system status, document and index routes."""

from fastapi import APIRouter, status

from app.api.deps import ServicesDep
from app.schemas.api import (
    DocumentsResponse,
    HealthResponse,
    JobStatus,
    RebuildRequest,
    SystemStatus,
)
from app.services.ingestion.pipeline import summarise

router = APIRouter()


@router.get("/health", response_model=HealthResponse, tags=["system"])
def health():
    return HealthResponse()


@router.get("/system/status", response_model=SystemStatus, tags=["system"])
def system_status(services: ServicesDep):
    return SystemStatus(
        backend={"state": "ok"},
        openai=services.llm.status(),
        vector_store=services.store.status(),
        embedding_model=services.embedder.status(),
        ingestion={**services.ingestion.status(), **summarise(services.ingestion.documents())},
        memory={"max_interactions": services.memory.max_interactions},
        feedback=services.feedback.totals(),
    )


@router.get("/documents", response_model=DocumentsResponse, tags=["documents"])
def documents(services: ServicesDep):
    return DocumentsResponse(
        documents=services.ingestion.documents(), ingestion=services.ingestion.status()
    )


@router.post(
    "/ingestion/run",
    response_model=JobStatus,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["documents"],
)
def run_ingestion(services: ServicesDep):
    """Download anything missing, process all papers and update the index."""
    services.ingestion.start_background()
    return services.ingestion.status()


@router.post(
    "/vector-store/rebuild",
    response_model=JobStatus,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["documents"],
)
def rebuild_index(services: ServicesDep, body: RebuildRequest | None = None):
    """Rebuild the FAISS index from the PDFs, reusing unchanged embeddings by default."""
    services.ingestion.start_background(force=bool(body and body.force_reembed))
    return services.ingestion.status()
