"""Request/response DTOs for the REST API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Chat -------------------------------------------------------------------
class ChatOptions(BaseModel):
    use_external: bool = True
    document_ids: list[str] = Field(default_factory=list, max_length=20)
    doc_types: list[str] = Field(default_factory=list, max_length=10)
    year_from: int | None = Field(default=None, ge=1900, le=2100)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None
    provider: str | None = Field(default=None, description="ollama | openai (default from settings)")
    options: ChatOptions = Field(default_factory=ChatOptions)


class ChatStartResponse(BaseModel):
    conversation_id: uuid.UUID
    run_id: uuid.UUID
    user_message_id: uuid.UUID
    provider: str
    model: str


class MessageOut(ORMModel):
    id: uuid.UUID
    role: str
    content: str
    structured: dict[str, Any] | None = None
    run_id: uuid.UUID | None = None
    created_at: datetime


class ConversationSummary(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int


class ConversationOut(ORMModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[MessageOut]


class RenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=300)


class AgentStepOut(ORMModel):
    node: str
    agent: str
    status: str
    attempt: int
    started_at: datetime
    duration_ms: int | None
    summary: dict[str, Any]
    error: str | None


class EvidenceOut(ORMModel):
    ref: str
    source_type: str
    title: str
    url: str | None
    year: int | None
    evidence_type: str
    passage: str
    score: float | None
    verification_level: str
    pmid: str | None
    doi: str | None
    document_id: uuid.UUID | None
    data: dict[str, Any]


class RunOut(ORMModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    question: str
    status: str
    llm_provider: str
    llm_model: str
    route: str | None
    duration_ms: int | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None
    steps: list[AgentStepOut]
    evidence: list[EvidenceOut]


# --- Documents ----------------------------------------------------------------
class DocumentOut(ORMModel):
    id: uuid.UUID
    title: str
    filename: str
    content_type: str
    size_bytes: int
    source: str | None
    source_url: str | None
    doc_type: str
    year: int | None
    license: str | None
    status: str
    page_count: int | None
    chunk_count: int
    ocr_pages: int
    error: str | None
    created_at: datetime
    indexed_at: datetime | None


class KBSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    top_k: int = Field(default=8, ge=1, le=30)
    document_ids: list[str] = Field(default_factory=list)
    doc_types: list[str] = Field(default_factory=list)
    rerank: bool = True


class KBSearchHit(BaseModel):
    chunk_id: str | None
    document_id: str | None
    title: str
    section: str | None
    page_start: int | None
    page_end: int | None
    text: str
    retrieval_score: float | None
    rerank_score: float | None
    doc_type: str


class ImportRequest(BaseModel):
    pmcid: str = Field(min_length=4, max_length=20)


# --- Research -----------------------------------------------------------------
class ResearchSearchRequest(BaseModel):
    query: str = Field(min_length=3, max_length=500)
    max_results: int = Field(default=10, ge=1, le=25)
    year_from: int | None = Field(default=None, ge=1900, le=2100)


class ResearchSessionOut(ORMModel):
    id: uuid.UUID
    query: str
    sources: list[str]
    result_count: int
    results: list[dict[str, Any]]
    comparison: dict[str, Any] | None
    created_at: datetime
    source_errors: dict[str, str] = Field(default_factory=dict)


class ResearchSessionSummary(ORMModel):
    id: uuid.UUID
    query: str
    result_count: int
    created_at: datetime


class CompareRequest(BaseModel):
    keys: list[str] = Field(min_length=2, max_length=5)
    provider: str | None = None


# --- Reports ------------------------------------------------------------------
class ReportCreateRequest(BaseModel):
    message_id: uuid.UUID


class ReportOut(ORMModel):
    id: uuid.UUID
    title: str
    conversation_id: uuid.UUID | None
    message_id: uuid.UUID | None
    markdown: str
    created_at: datetime


class ReportSummary(ORMModel):
    id: uuid.UUID
    title: str
    conversation_id: uuid.UUID | None
    created_at: datetime
