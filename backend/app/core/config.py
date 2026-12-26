"""Central application configuration, read from environment variables and `.env`."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # OpenAI: used for generation only, never for embeddings.
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = "gpt-4.1-mini"
    openai_timeout_seconds: float = Field(60, gt=0)
    openai_max_retries: int = Field(3, ge=0, le=10)
    openai_temperature: float | None = 0.1
    openai_max_output_tokens: int = Field(900, ge=50)
    openai_input_cost_per_1m: float | None = None
    openai_output_cost_per_1m: float | None = None

    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_batch_size: int = Field(64, ge=1)

    chunk_size: int = Field(800, ge=100)
    chunk_overlap: int = Field(150, ge=0)

    retrieval_top_k: int = Field(6, ge=1, le=20)
    retrieval_min_score: float = Field(0.30, ge=-1, le=1)
    max_context_chars: int = Field(9000, ge=500)

    memory_max_interactions: int = Field(4, ge=1)

    cors_origins: str = "http://localhost:5180,http://127.0.0.1:5180"
    max_request_bytes: int = Field(65536, ge=1024)
    auto_ingest_on_startup: bool = True
    log_level: str = "INFO"

    data_dir: Path = PROJECT_ROOT / "data"
    evaluation_dir: Path = PROJECT_ROOT / "evaluation"

    @field_validator(
        "openai_temperature", "openai_input_cost_per_1m", "openai_output_cost_per_1m", mode="before"
    )
    @classmethod
    def _blank_is_none(cls, value):
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def _overlap_below_size(self):
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        return self

    @property
    def openai_configured(self) -> bool:
        return bool(self.openai_api_key.get_secret_value().strip())

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def vector_store_dir(self) -> Path:
        return self.data_dir / "vector_store"

    @property
    def database_path(self) -> Path:
        return self.data_dir / "app.db"


@lru_cache
def get_settings() -> Settings:
    return Settings()
