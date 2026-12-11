"""Application configuration loaded from environment variables / `.env`.

All tunables live here so that no module reads `os.environ` directly.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Typed settings. Values come from env vars, then `.env` at project root."""

    model_config = SettingsConfigDict(
        env_file=(PROJECT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = "Medical AI Multi-Agent Assistant"
    app_env: str = "development"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173"

    # Databases
    database_url: str = "postgresql+psycopg://medai:change-me-local-only@localhost:5432/medai"
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "medical_kb"

    # Embeddings / reranking
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    sparse_model: str = "Qdrant/bm25"
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    model_cache_dir: Path = PROJECT_DIR / "data" / "models"

    # LLM
    llm_provider: str = "ollama"
    llm_temperature: float = 0.1
    llm_timeout_seconds: float = 300
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_num_ctx: int = 6144
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"

    # External scientific APIs
    ncbi_api_key: str = ""
    ncbi_email: str = ""
    external_api_timeout_seconds: float = 20
    research_max_results: int = Field(default=5, ge=1, le=25)

    # Workflow
    rag_top_k: int = Field(default=8, ge=1, le=50)
    evidence_max_items: int = Field(default=8, ge=1, le=30)
    evidence_max_per_source: int = Field(default=3, ge=1, le=30)
    min_relevance_score: float = 0.0
    min_relevant_evidence: int = 2
    max_query_refinements: int = Field(default=1, ge=0, le=3)
    max_answer_revisions: int = Field(default=1, ge=0, le=3)
    outdated_after_years: int = 10

    # Storage / uploads
    documents_dir: Path = PROJECT_DIR / "data" / "documents"
    reports_dir: Path = PROJECT_DIR / "data" / "reports"
    max_upload_mb: int = 25
    ocr_enabled: bool = True
    ocr_languages: str = "eng"

    # Runs the ingestion worker as a background thread of the API process.
    ingestion_worker_enabled: bool = True

    @field_validator("model_cache_dir", "documents_dir", "reports_dir", mode="after")
    @classmethod
    def _resolve_relative_to_backend(cls, value: Path) -> Path:
        # Relative paths in .env are resolved from the backend directory so the
        # app behaves the same whatever the current working directory is.
        return value if value.is_absolute() else (BACKEND_DIR / value).resolve()

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def openai_enabled(self) -> bool:
        return bool(self.openai_api_key.strip())

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
