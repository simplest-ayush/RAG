"""Application errors. Each carries a stable code, HTTP status and user-safe message."""


class AppError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str, *, code: str | None = None, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class IngestionError(AppError):
    status_code = 502
    code = "ingestion_failed"


class EmbeddingError(AppError):
    status_code = 503
    code = "embedding_unavailable"


class VectorStoreError(AppError):
    status_code = 503
    code = "vector_store_unavailable"


class LLMError(AppError):
    status_code = 502
    code = "llm_error"


class LLMNotConfiguredError(LLMError):
    status_code = 503
    code = "llm_not_configured"

    def __init__(self):
        super().__init__(
            "OpenAI is not configured. Set OPENAI_API_KEY in the .env file and restart the backend."
        )
