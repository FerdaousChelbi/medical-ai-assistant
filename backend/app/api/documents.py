"""Knowledge-base endpoints: upload, list, delete, re-index, search, import."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ValidationFailedError
from app.database.session import get_db
from app.rag.retriever import rerank_evidence, search_kb
from app.rag.vector_store import SearchFilters
from app.schemas.api import DocumentOut, ImportRequest, KBSearchHit, KBSearchRequest
from app.services import document_service

router = APIRouter(prefix="/documents", tags=["knowledge-base"])


@router.post("", response_model=DocumentOut, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None, max_length=500),
    doc_type: str = Form(default="other"),
    year: int | None = Form(default=None),
    source: str | None = Form(default=None, max_length=300),
    source_url: str | None = Form(default=None, max_length=1000),
    license: str | None = Form(default=None, max_length=100),
    db: Session = Depends(get_db),
):
    """Upload a PDF / TXT / MD file. It is queued and indexed asynchronously by the worker."""
    limit = get_settings().max_upload_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise ValidationFailedError(f"File exceeds the {get_settings().max_upload_mb} MB limit.")
    return document_service.create_document(
        db, filename=file.filename or "upload", data=data, title=title, doc_type=doc_type, year=year,
        source=source, source_url=source_url, license=license,
    )


@router.post("/import/europepmc", response_model=DocumentOut, status_code=201)
def import_europepmc(body: ImportRequest, db: Session = Depends(get_db)):
    """Import an open-access (Creative Commons) article from Europe PMC by PMCID."""
    return document_service.import_from_europepmc(db, body.pmcid)


@router.get("", response_model=list[DocumentOut])
def list_documents(db: Session = Depends(get_db)):
    return document_service.list_documents(db)


@router.get("/stats")
def stats(db: Session = Depends(get_db)) -> dict:
    return document_service.kb_stats(db)


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: uuid.UUID, db: Session = Depends(get_db)):
    return document_service.get_document(db, document_id)


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    document_service.delete_document(db, document_id)


@router.post("/{document_id}/reindex", response_model=DocumentOut)
def reindex_document(document_id: uuid.UUID, db: Session = Depends(get_db)):
    return document_service.reindex_document(db, document_id)


@router.post("/search", response_model=list[KBSearchHit])
def search_documents(body: KBSearchRequest) -> list[KBSearchHit]:
    """Direct hybrid search over the knowledge base (no LLM)."""
    filters = SearchFilters(document_ids=body.document_ids or None, doc_types=body.doc_types or None)
    evidence = search_kb([body.query], filters, top_k=body.top_k)
    if body.rerank:
        evidence = rerank_evidence(body.query, evidence)
    return [
        KBSearchHit(chunk_id=e.chunk_id, document_id=e.document_id, title=e.title, section=e.section,
                    page_start=e.page_start, page_end=e.page_end, text=e.passage, retrieval_score=e.retrieval_score,
                    rerank_score=e.rerank_score, doc_type=e.evidence_type)
        for e in evidence[: body.top_k]
    ]
