"""Sentence Transformers embeddings. Runs locally and is independent of the OpenAI model."""

import logging
import threading
from typing import Protocol

import numpy as np

from app.core.errors import EmbeddingError

logger = logging.getLogger(__name__)


class Embedder(Protocol):
    """The interface other services depend on; tests supply a small deterministic version."""

    model_name: str

    def embed(self, texts: list[str]) -> np.ndarray: ...

    def status(self) -> dict: ...


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str, batch_size: int = 64):
        self.model_name = model_name
        self._batch_size = batch_size
        self._model = None
        self._error: str | None = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                try:
                    # Imported here because loading torch takes several seconds.
                    from sentence_transformers import SentenceTransformer

                    try:
                        # Prefer the cached copy: starts faster and works offline.
                        self._model = SentenceTransformer(
                            self.model_name, device="cpu", local_files_only=True
                        )
                    except Exception:
                        logger.info("embedding_model_download", extra={"model": self.model_name})
                        self._model = SentenceTransformer(self.model_name, device="cpu")
                    self._error = None
                except Exception as exc:
                    self._error = "The embedding model could not be loaded."
                    logger.exception("embedding_model_load_failed")
                    raise EmbeddingError(self._error) from exc
            return self._model

    def embed(self, texts: list[str]) -> np.ndarray:
        """Return L2-normalised float32 vectors, one row per text."""
        model = self._load()
        try:
            vectors = model.encode(
                texts,
                batch_size=self._batch_size,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
        except Exception as exc:
            logger.exception("embedding_failed", extra={"count": len(texts)})
            raise EmbeddingError("Embedding generation failed.") from exc
        return np.asarray(vectors, dtype=np.float32)

    def status(self) -> dict:
        state = "error" if self._error else "ready" if self._model is not None else "not_loaded"
        return {"state": state, "model": self.model_name, "detail": self._error}
