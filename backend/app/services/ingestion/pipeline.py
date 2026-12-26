"""Coordinates download, extraction, chunking, embedding and indexing."""

import json
import logging
import threading
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from app.core.errors import AppError, ConflictError
from app.core.files import write_json_atomic
from app.models.domain import Chunk, PaperSource
from app.services.chunking.chunker import RecursiveChunker
from app.services.embeddings.embedder import Embedder
from app.services.ingestion.downloader import PdfDownloader
from app.services.ingestion.extractor import extract_pages
from app.services.vector_store.faiss_store import FaissVectorStore

logger = logging.getLogger(__name__)


def embedding_text(short_name: str, chunk: Chunk) -> str:
    """Prefix the paper name: most chunks never say which paper they belong to."""
    return f"{short_name}: {chunk.chunk_text}"


class IngestionPipeline:
    def __init__(
        self,
        papers: tuple[PaperSource, ...],
        downloader: PdfDownloader,
        chunker: RecursiveChunker,
        chunk_config: dict,
        embedder: Embedder,
        store: FaissVectorStore,
        processed_dir: Path,
    ):
        self._papers = papers
        self._downloader = downloader
        self._chunker = chunker
        self._chunk_config = chunk_config
        self._embedder = embedder
        self._store = store
        self._processed_dir = processed_dir
        self._run_lock = threading.Lock()
        self._state = {"state": "idle", "step": None, "error": None, "finished_at": None}
        self._documents = {p.document_id: self._blank_record() for p in papers}
        self._restore()

    # --- status ----------------------------------------------------------------------------

    def status(self) -> dict:
        return dict(self._state)

    def documents(self) -> list[dict]:
        index_ready = self._store.status()["state"] == "ready"
        return [
            {
                "document_id": p.document_id,
                "title": p.title,
                "short_name": p.short_name,
                "source_url": p.source_url,
                **self._documents[p.document_id],
                "indexed": index_ready and self._documents[p.document_id]["status"] == "completed",
            }
            for p in self._papers
        ]

    # --- running ---------------------------------------------------------------------------

    def start_background(self, *, force: bool = False) -> None:
        """Start a run in a thread. Raises ConflictError if one is already active."""
        self._acquire()
        threading.Thread(target=self._guarded_run, args=(force,), daemon=True).start()

    def run(self, *, force: bool = False) -> dict:
        """Run in the calling thread. `force` re-embeds chunks that have not changed."""
        self._acquire()
        self._guarded_run(force)
        return self.status()

    def _acquire(self) -> None:
        if not self._run_lock.acquire(blocking=False):
            raise ConflictError("Ingestion is already running.", code="ingestion_running")
        self._state = {"state": "running", "step": "starting", "error": None, "finished_at": None}

    def _guarded_run(self, force: bool) -> None:
        error = None
        try:
            self._ingest(force)
        except AppError as exc:
            error = exc.message
            logger.error("ingestion_failed", extra={"code": exc.code})
        except Exception:
            error = "Ingestion failed unexpectedly. See the backend log."
            logger.exception("ingestion_failed")
        finally:
            self._state = {
                "state": "failed" if error else "completed",
                "step": None,
                "error": error,
                "finished_at": _now(),
            }
            self._run_lock.release()

    def _ingest(self, force: bool) -> None:
        chunks: list[Chunk] = []
        failures = []
        for paper in self._papers:
            self._step(f"processing {paper.short_name}")
            try:
                chunks.extend(self._process(paper))
            except AppError as exc:
                failures.append(paper.short_name)
                self._documents[paper.document_id] = {
                    **self._blank_record(), "status": "failed", "error": exc.message
                }
        if failures:
            # Keep the previous complete index rather than replacing it with a partial one.
            raise AppError(f"Could not process: {', '.join(failures)}. The index was not changed.")
        self._step("embedding")
        vectors = self._embed(chunks, force)
        self._step("indexing")
        self._store.replace(chunks, vectors, self._chunk_config)
        write_json_atomic(self._processed_dir / "documents.json", self._documents)

    def _process(self, paper: PaperSource) -> list[Chunk]:
        pages = extract_pages(self._downloader.ensure(paper))
        chunks = self._chunker.chunk_document(paper, pages)
        write_json_atomic(
            self._processed_dir / f"{paper.document_id}.json",
            {
                "document_id": paper.document_id,
                "title": paper.title,
                "source_url": paper.source_url,
                "pages": [{"page_number": p.page_number, "text": p.text} for p in pages],
            },
        )
        self._documents[paper.document_id] = {
            "status": "completed",
            "page_count": len(pages),
            "chunk_count": len(chunks),
            "error": None,
            "ingested_at": _now(),
        }
        return chunks

    def _embed(self, chunks: list[Chunk], force: bool) -> np.ndarray:
        known = {} if force else self._store.existing_vectors()
        names = {p.document_id: p.short_name for p in self._papers}
        missing = [c for c in chunks if c.chunk_id not in known]
        if missing:
            texts = [embedding_text(names[c.document_id], c) for c in missing]
            known.update(zip((c.chunk_id for c in missing), self._embedder.embed(texts), strict=True))
        logger.info(
            "chunks_embedded", extra={"embedded": len(missing), "reused": len(chunks) - len(missing)}
        )
        return np.stack([known[c.chunk_id] for c in chunks])

    # --- helpers ---------------------------------------------------------------------------

    def _step(self, step: str) -> None:
        self._state = {**self._state, "step": step}

    @staticmethod
    def _blank_record() -> dict:
        return {
            "status": "pending", "page_count": 0, "chunk_count": 0, "error": None, "ingested_at": None,
        }

    def _restore(self) -> None:
        """Recover per-document counts from the last completed run."""
        try:
            saved = json.loads((self._processed_dir / "documents.json").read_text("utf-8"))
        except (OSError, ValueError):
            return
        for document_id in self._documents.keys() & saved.keys():
            self._documents[document_id] = {**self._blank_record(), **saved[document_id]}
        dates = [d["ingested_at"] for d in self._documents.values() if d["ingested_at"]]
        if dates and all(d["status"] == "completed" for d in self._documents.values()):
            self._state = {**self._state, "state": "completed", "finished_at": max(dates)}


def summarise(documents: list[dict]) -> dict:
    counts = Counter(d["status"] for d in documents)
    return {
        "total": len(documents),
        "completed": counts["completed"],
        "failed": counts["failed"],
        "chunks": sum(d["chunk_count"] for d in documents),
        "pages": sum(d["page_count"] for d in documents),
    }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
