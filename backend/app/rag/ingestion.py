"""Ingestion pipeline: extract → clean → chunk → embed → index (one document)."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

from app.rag import vector_store
from app.rag.chunking import chunk_pages
from app.rag.cleaning import clean_pages
from app.rag.extraction import extract

logger = logging.getLogger(__name__)


@dataclass
class DocumentInfo:
    id: str
    title: str
    file_path: Path
    content_type: str
    doc_type: str
    year: int | None
    source: str | None
    source_url: str | None
    license: str | None


@dataclass
class IngestionResult:
    page_count: int
    chunk_count: int
    ocr_pages: int
    duration_ms: int
    warnings: list[str] = field(default_factory=list)


class EmptyDocumentError(ValueError):
    """No usable text could be extracted."""


def ingest(doc: DocumentInfo) -> IngestionResult:
    started = time.perf_counter()
    extracted = extract(doc.file_path, doc.content_type)
    pages = clean_pages(extracted.pages)
    chunks = chunk_pages(pages)
    if not chunks:
        hint = " The PDF seems to be scanned and OCR is unavailable." if extracted.warnings else ""
        raise EmptyDocumentError(f"No extractable text found in document.{hint}")

    payloads = [
        {
            "chunk_id": c.chunk_id(doc.id),
            "document_id": doc.id,
            "chunk_index": c.index,
            "text": c.text,
            "title": doc.title,
            "section": c.section,
            "page_start": c.page_start,
            "page_end": c.page_end,
            "doc_type": doc.doc_type,
            "year": doc.year,
            "source": doc.source,
            "source_url": doc.source_url,
            "license": doc.license,
        }
        for c in chunks
    ]
    # Re-indexing must never leave stale vectors behind.
    vector_store.delete_document_vectors(doc.id)
    vector_store.upsert_chunks(payloads)
    duration = int((time.perf_counter() - started) * 1000)
    logger.info("Indexed document", extra={"document_id": doc.id, "duration_ms": duration})
    return IngestionResult(
        page_count=extracted.page_count,
        chunk_count=len(chunks),
        ocr_pages=extracted.ocr_pages,
        duration_ms=duration,
        warnings=extracted.warnings,
    )
