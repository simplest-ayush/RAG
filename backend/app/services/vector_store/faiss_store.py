"""Persistent FAISS index with chunk metadata stored beside it.

Files in the store directory:
  index.faiss    vectors (exact inner-product search over normalised vectors = cosine)
  chunks.json    chunk records, in the same order as the vectors
  manifest.json  model, dimension, count and checksums used to detect corruption
"""

import hashlib
import json
import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import faiss
import numpy as np

from app.core.errors import VectorStoreError
from app.core.files import write_bytes_atomic
from app.models.domain import Chunk

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Snapshot:
    """An immutable index state, swapped as a whole so searches never see a partial one."""

    index: faiss.Index
    chunks: list[Chunk]
    manifest: dict


class FaissVectorStore:
    def __init__(self, directory: Path, embedding_model: str):
        self._dir = directory
        self._model = embedding_model
        self._snapshot: _Snapshot | None = None
        self._state = "missing"
        self._detail: str | None = "No index has been built yet."
        self._write_lock = threading.Lock()

    # --- lifecycle -------------------------------------------------------------------------

    def load(self) -> bool:
        """Load the saved index. Returns False, and records why, if it is unusable."""
        if not (self._dir / "manifest.json").exists():
            self._mark("missing", "No index has been built yet.")
            return False
        try:
            manifest = json.loads((self._dir / "manifest.json").read_text("utf-8"))
            index_bytes = (self._dir / "index.faiss").read_bytes()
            chunk_bytes = (self._dir / "chunks.json").read_bytes()
            if manifest["index_sha256"] != _sha256(index_bytes):
                raise ValueError("index checksum mismatch")
            if manifest["chunks_sha256"] != _sha256(chunk_bytes):
                raise ValueError("chunk metadata checksum mismatch")
            index = faiss.deserialize_index(np.frombuffer(index_bytes, dtype=np.uint8))
            chunks = [Chunk(**record) for record in json.loads(chunk_bytes)]
            if index.ntotal != len(chunks):
                raise ValueError("vector and chunk counts differ")
        except Exception as exc:
            logger.warning("vector_store_corrupted", extra={"reason": str(exc)})
            self._mark("corrupted", "The saved index is damaged. Rebuild it to continue.")
            return False
        if manifest["embedding_model"] != self._model:
            self._mark("outdated", "The index was built with another embedding model. Rebuild it.")
            return False
        self._snapshot = _Snapshot(index, chunks, manifest)
        self._mark("ready", None)
        return True

    def replace(self, chunks: list[Chunk], vectors: np.ndarray, config: dict) -> None:
        """Build a new index from scratch, save it, then make it live."""
        if not chunks or vectors.ndim != 2 or len(chunks) != len(vectors):
            raise VectorStoreError("Chunks and vectors do not match; index was not changed.")
        if len({c.chunk_id for c in chunks}) != len(chunks):
            raise VectorStoreError("Duplicate chunk identifiers; index was not changed.")
        with self._write_lock:
            index = faiss.IndexFlatIP(vectors.shape[1])
            index.add(np.ascontiguousarray(vectors, dtype=np.float32))
            index_bytes = faiss.serialize_index(index).tobytes()
            chunk_bytes = json.dumps([c.to_dict() for c in chunks], ensure_ascii=False).encode()
            manifest = {
                "embedding_model": self._model,
                "dimension": int(vectors.shape[1]),
                "count": len(chunks),
                "index_type": "IndexFlatIP",
                "chunking": config,
                "built_at": datetime.now(timezone.utc).isoformat(),
                "index_sha256": _sha256(index_bytes),
                "chunks_sha256": _sha256(chunk_bytes),
            }
            write_bytes_atomic(self._dir / "index.faiss", index_bytes)
            write_bytes_atomic(self._dir / "chunks.json", chunk_bytes)
            # Written last: a crash before this point fails the checksum test on load.
            write_bytes_atomic(self._dir / "manifest.json", json.dumps(manifest, indent=2).encode())
            self._snapshot = _Snapshot(index, chunks, manifest)
            self._mark("ready", None)
        logger.info("vector_store_built", extra={"chunks": len(chunks)})

    # --- queries ---------------------------------------------------------------------------

    def search(self, vector: np.ndarray, limit: int) -> list[tuple[Chunk, float]]:
        """Return up to `limit` (chunk, cosine similarity) pairs, best first."""
        snapshot = self._require()
        query = np.asarray(vector, dtype=np.float32).reshape(1, -1)
        if query.shape[1] != snapshot.index.d:
            raise VectorStoreError("Query and index dimensions differ. Rebuild the index.")
        scores, rows = snapshot.index.search(query, min(limit, len(snapshot.chunks)))
        return [
            (snapshot.chunks[row], float(score))
            for score, row in zip(scores[0], rows[0], strict=True)
            if row >= 0
        ]

    def existing_vectors(self) -> dict[str, np.ndarray]:
        """Vectors by chunk ID, so unchanged chunks need not be embedded again."""
        if self._snapshot is None:
            return {}
        vectors = self._snapshot.index.reconstruct_n(0, len(self._snapshot.chunks))
        return {c.chunk_id: v for c, v in zip(self._snapshot.chunks, vectors, strict=True)}

    @property
    def size(self) -> int:
        return len(self._snapshot.chunks) if self._snapshot else 0

    def status(self) -> dict:
        manifest = self._snapshot.manifest if self._snapshot else {}
        return {
            "state": self._state,
            "detail": self._detail,
            "vector_count": self.size,
            "dimension": manifest.get("dimension"),
            "index_type": manifest.get("index_type"),
            "built_at": manifest.get("built_at"),
            "chunking": manifest.get("chunking"),
        }

    def _require(self) -> _Snapshot:
        if self._snapshot is None:
            raise VectorStoreError(self._detail or "The vector index is not available.")
        return self._snapshot

    def _mark(self, state: str, detail: str | None) -> None:
        self._state, self._detail = state, detail
        if state != "ready":
            self._snapshot = None


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
