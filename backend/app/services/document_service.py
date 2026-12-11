"""Knowledge-base use cases: upload, list, delete, re-index, search, import."""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError, ValidationFailedError
from app.models.entities import Document, IngestionJob
from app.rag import vector_store
from app.rag.ingestion import DocumentInfo, ingest
from app.research import europepmc

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".pdf": "application/pdf", ".txt": "text/plain", ".md": "text/markdown"}
DOC_TYPES = {"guideline", "systematic_review", "review", "article", "rct", "textbook", "fact_sheet", "other"}


def _validate_upload(filename: str, data: bytes) -> tuple[str, str]:
    settings = get_settings()
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationFailedError(f"Unsupported file type '{ext}'. Allowed: {', '.join(ALLOWED_EXTENSIONS)}")
    if not data:
        raise ValidationFailedError("Empty file.")
    if len(data) > settings.max_upload_bytes:
        raise ValidationFailedError(f"File exceeds the {settings.max_upload_mb} MB limit.")
    if ext == ".pdf" and not data[:1024].lstrip().startswith(b"%PDF-"):
        raise ValidationFailedError("File content is not a valid PDF (bad signature).")
    if ext in (".txt", ".md"):
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValidationFailedError("Text files must be UTF-8 encoded.") from exc
    return ext, ALLOWED_EXTENSIONS[ext]


def _store_file(data: bytes, ext: str) -> Path:
    directory = get_settings().documents_dir
    directory.mkdir(parents=True, exist_ok=True)
    # Server-generated file names: never trust the client file name on disk.
    path = directory / f"{uuid.uuid4().hex}{ext}"
    path.write_bytes(data)
    return path


def create_document(
    db: Session,
    *,
    filename: str,
    data: bytes,
    title: str | None = None,
    doc_type: str = "other",
    year: int | None = None,
    source: str | None = None,
    source_url: str | None = None,
    license: str | None = None,
) -> Document:
    ext, content_type = _validate_upload(filename, data)
    if doc_type not in DOC_TYPES:
        raise ValidationFailedError(f"doc_type must be one of {sorted(DOC_TYPES)}")
    if year is not None and not (1900 <= year <= datetime.now().year + 1):
        raise ValidationFailedError("year is out of range")
    sha = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Document).where(Document.sha256 == sha))
    if existing:
        raise ConflictError(f"This document is already in the knowledge base as '{existing.title}' ({existing.id}).")

    path = _store_file(data, ext)
    safe_name = Path(filename).name[:300]
    document = Document(
        title=(title or Path(safe_name).stem).strip()[:500] or "Untitled",
        filename=safe_name,
        file_path=str(path),
        content_type=content_type,
        size_bytes=len(data),
        sha256=sha,
        doc_type=doc_type,
        year=year,
        source=source,
        source_url=source_url,
        license=license,
        status="queued",
    )
    db.add(document)
    db.flush()
    db.add(IngestionJob(document_id=document.id))
    db.flush()
    return document


def import_from_europepmc(db: Session, pmcid: str) -> Document:
    """Import an open-access article (reusable licence only) from Europe PMC into the KB."""
    pmcid = pmcid.strip().upper()
    if not pmcid.startswith("PMC") or not pmcid[3:].isdigit():
        raise ValidationFailedError("A valid PMCID is required (e.g. PMC1234567).")
    pub = europepmc.get_by_pmcid(pmcid)
    if pub is None:
        raise NotFoundError(f"{pmcid} not found in Europe PMC.")
    if not pub.is_open_access or not europepmc.is_reusable_license(pub.license):
        raise ValidationFailedError(
            f"{pmcid} is not open access under a reusable Creative Commons licence (licence: {pub.license or 'unknown'})."
        )
    text = europepmc.fetch_full_text(pmcid)
    header = f"{pub.title}\n\n"
    doc_type = {"guideline": "guideline", "systematic_review": "systematic_review", "meta_analysis": "systematic_review",
                "review": "review", "rct": "rct"}.get(pub.evidence_type, "article")
    return create_document(
        db,
        filename=f"{pmcid}.txt",
        data=(header + text).encode("utf-8"),
        title=pub.title,
        doc_type=doc_type,
        year=pub.year,
        source=f"Europe PMC {pmcid}" + (f" / {pub.journal}" if pub.journal else ""),
        source_url=f"https://europepmc.org/article/PMC/{pmcid}",
        license=pub.license,
    )


def list_documents(db: Session) -> list[Document]:
    return list(db.scalars(select(Document).order_by(Document.created_at.desc())))


def get_document(db: Session, document_id: uuid.UUID) -> Document:
    doc = db.get(Document, document_id)
    if doc is None:
        raise NotFoundError("Document not found.")
    return doc


def delete_document(db: Session, document_id: uuid.UUID) -> None:
    """Delete vectors first, then the file, then the row — no orphaned vectors."""
    doc = get_document(db, document_id)
    vector_store.delete_document_vectors(str(doc.id))
    try:
        Path(doc.file_path).unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Could not delete file %s: %s", doc.file_path, exc)
    db.delete(doc)


def reindex_document(db: Session, document_id: uuid.UUID) -> Document:
    doc = get_document(db, document_id)
    if doc.status in ("queued", "processing"):
        raise ConflictError("Document is already being processed.")
    doc.status = "queued"
    doc.error = None
    db.add(IngestionJob(document_id=doc.id))
    return doc


def kb_stats(db: Session) -> dict:
    rows = db.execute(select(Document.status, func.count()).group_by(Document.status)).all()
    by_status = {s: c for s, c in rows}
    chunks = db.scalar(select(func.coalesce(func.sum(Document.chunk_count), 0)).where(Document.status == "indexed"))
    return {"documents": sum(by_status.values()), "by_status": by_status, "chunks": int(chunks or 0)}


# --------------------------------------------------------------------------- #
# Job processing (used by the worker)
# --------------------------------------------------------------------------- #
def claim_next_job(db: Session) -> IngestionJob | None:
    stmt = (
        select(IngestionJob)
        .where(IngestionJob.status == "queued")
        .order_by(IngestionJob.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    job = db.scalar(stmt)
    if job is None:
        return None
    job.status = "processing"
    job.attempts += 1
    job.started_at = datetime.now(timezone.utc)
    job.document.status = "processing"
    return job


def process_job(job_id: uuid.UUID) -> None:
    """Run ingestion for a claimed job and record the outcome."""
    from app.database.session import session_scope

    with session_scope() as db:
        job = db.get(IngestionJob, job_id)
        if job is None:
            return
        doc = job.document
        info = DocumentInfo(
            id=str(doc.id), title=doc.title, file_path=Path(doc.file_path), content_type=doc.content_type,
            doc_type=doc.doc_type, year=doc.year, source=doc.source, source_url=doc.source_url, license=doc.license,
        )
    try:
        result = ingest(info)
        with session_scope() as db:
            job = db.get(IngestionJob, job_id)
            if job is None:  # document deleted meanwhile → clean up vectors
                vector_store.delete_document_vectors(info.id)
                return
            job.status = "done"
            job.finished_at = datetime.now(timezone.utc)
            doc = job.document
            doc.status = "indexed"
            doc.page_count = result.page_count
            doc.chunk_count = result.chunk_count
            doc.ocr_pages = result.ocr_pages
            doc.error = "; ".join(result.warnings) or None
            doc.indexed_at = datetime.now(timezone.utc)
    except Exception as exc:  # noqa: BLE001 - any failure must be recorded on the job
        logger.exception("Ingestion failed for document %s", info.id)
        with session_scope() as db:
            job = db.get(IngestionJob, job_id)
            if job is not None:
                job.status = "failed"
                job.error = str(exc)[:2000]
                job.finished_at = datetime.now(timezone.utc)
                job.document.status = "failed"
                job.document.error = str(exc)[:2000]
