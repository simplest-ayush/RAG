"""Builds the service graph once. This is the only place that knows concrete classes."""

from dataclasses import dataclass

from app.core.config import Settings
from app.core.database import Database
from app.services.chunking.chunker import RecursiveChunker
from app.services.embeddings.embedder import Embedder, SentenceTransformerEmbedder
from app.services.evaluation.llm_judges import QualityJudge, RagasScorer
from app.services.evaluation.runner import EvaluationRunner
from app.services.feedback.service import FeedbackService
from app.services.generation.chat import ChatService
from app.services.generation.llm import OpenAIService
from app.services.ingestion.downloader import PdfDownloader
from app.services.ingestion.pipeline import IngestionPipeline
from app.services.ingestion.sources import PAPERS
from app.services.memory.conversation import ConversationMemory
from app.services.retrieval.retriever import Retriever
from app.services.vector_store.faiss_store import FaissVectorStore


@dataclass(frozen=True)
class Services:
    settings: Settings
    embedder: Embedder
    store: FaissVectorStore
    ingestion: IngestionPipeline
    retriever: Retriever
    llm: OpenAIService
    memory: ConversationMemory
    feedback: FeedbackService
    chat: ChatService
    evaluation: EvaluationRunner


def build_services(
    settings: Settings, *, embedder: Embedder | None = None, llm: OpenAIService | None = None
) -> Services:
    embedder = embedder or SentenceTransformerEmbedder(
        settings.embedding_model, settings.embedding_batch_size
    )
    llm = llm or OpenAIService(settings)
    chunk_config = {"chunk_size": settings.chunk_size, "chunk_overlap": settings.chunk_overlap}

    store = FaissVectorStore(settings.vector_store_dir, settings.embedding_model)
    store.load()
    ingestion = IngestionPipeline(
        PAPERS, PdfDownloader(settings.raw_dir), RecursiveChunker(**chunk_config), chunk_config,
        embedder, store, settings.processed_dir,
    )
    retriever = Retriever(
        PAPERS, embedder, store, settings.retrieval_top_k, settings.retrieval_min_score,
        settings.max_context_chars,
    )
    database = Database(settings.database_path)
    memory = ConversationMemory(database, settings.memory_max_interactions)
    feedback = FeedbackService(database)
    chat = ChatService(PAPERS, retriever, llm, memory, feedback)
    evaluation = EvaluationRunner(
        settings.evaluation_dir, retriever, chat, memory, llm,
        RagasScorer(settings, embedder), QualityJudge(llm),
        {
            **chunk_config,
            "embedding_model": settings.embedding_model,
            "top_k": settings.retrieval_top_k,
            "min_score": settings.retrieval_min_score,
        },
    )
    return Services(
        settings, embedder, store, ingestion, retriever, llm, memory, feedback, chat, evaluation
    )
